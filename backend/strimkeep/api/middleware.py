"""HTTP 中间件与异常处理：CSP/Origin 校验/请求体上限/统一错误 DTO。"""
import os
import secrets
import time
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from strimkeep.adapters.cloud_errors import CloudError
from strimkeep.app.http_guard import RequestBodyLimit, WRITE_METHODS


def install_middleware(app, store):
    app.add_middleware(RequestBodyLimit)

    @app.middleware('http')
    async def headers_and_origin(request: Request, call_next):
        # 每个请求一个短 id，便于串起一次请求的多条日志。
        request_id = request.headers.get('x-request-id') or secrets.token_hex(4)
        started = time.monotonic()
        if request.method in WRITE_METHODS:
            origin = request.headers.get('origin')
            allowed = {x.strip().rstrip('/') for x in os.environ.get('ALLOWED_ORIGINS', '').split(',') if x.strip()}
            if origin and origin.rstrip('/') not in allowed and urlsplit(origin).netloc.lower() != request.headers.get('host', '').lower():
                return JSONResponse({'error': {'code': 'ORIGIN_REJECTED', 'message': '请求来源不匹配。'}},
                                    403, headers={'X-Request-Id': request_id})
        response = await call_next(request)
        elapsed = time.monotonic() - started
        response.headers['X-Request-Id'] = request_id
        # 请求计数：只用路由模板做 label（避免 /play115/<pickcode> 制造无限基数）。
        metrics = getattr(app.state, 'metrics', None)
        if metrics is not None:
            route = getattr(request.scope.get('route'), 'path', '')
            metrics.record_request(request.method, route or 'unmatched', response.status_code)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Frame-Options'] = 'DENY'
        # 管理界面经 frp 暴露到公网端口，明确禁止搜索引擎收录与传感器访问。
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
        # Hashed Vite assets never change content, so they can be cached for a
        # year; HTML and every API response stay uncached.
        hashed = request.url.path.startswith('/assets/') and response.status_code in (200, 304)
        response.headers['Cache-Control'] = ('public, max-age=31536000, immutable'
                                             if hashed else 'no-store')
        response.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data: https: http:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.exception_handler(HTTPException)
    async def http_error(_, exc):
        return JSONResponse({'error': {'code': f'HTTP_{exc.status_code}', 'message': exc.detail}},
                            exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        # Pydantic validation input can contain passwords or cookies; do not echo it.
        return JSONResponse({'error': {'code': 'INVALID_INPUT', 'message': '输入格式不正确，请检查字段。'}}, 422)

    @app.exception_handler(CloudError)
    async def cloud_error(_, exc):
        return JSONResponse({'error': {'code': exc.code, 'message': str(exc)}}, exc.status)

    @app.exception_handler(Exception)
    async def unexpected(request, exc):
        route = request.scope.get('route')
        endpoint = getattr(route, 'path', None) or '未匹配接口'
        store.event('error', '内部操作失败；接口：' + endpoint + '；错误类别：' + type(exc).__name__)
        return JSONResponse({'error': {'code': 'INTERNAL_ERROR', 'message': '内部操作失败，请检查运行状态和数据目录权限。'}}, 500)
