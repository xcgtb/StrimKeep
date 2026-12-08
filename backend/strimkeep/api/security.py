"""鉴权：会话校验、CSRF 双提交、登录/登出/会话查询。"""
import hmac
import os

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from strimkeep.api.schemas import Login
from strimkeep.persistence.store import SESSION_SECONDS, digest


def install_auth(app, store):
    async def admin(request: Request):
        session = store.session(request.cookies.get('strimkeep_session', ''))
        if not session:
            raise HTTPException(401, '请先登录管理界面。')
        if request.method not in ('GET', 'HEAD'):
            if not hmac.compare_digest(request.headers.get('x-csrf-token', ''), session['csrf']):
                raise HTTPException(403, '会话校验失败，请刷新页面后重试。')
        return session

    @app.post('/api/v1/auth/login')
    async def login(body: Login, request: Request):
        peer = request.client.host if request.client else 'unknown'
        if not await app.state.login_guard.verify(store.authenticate, peer, body.username, body.password):
            raise HTTPException(401, '账号或密码不正确。')
        token, csrf = store.new_session()
        response = JSONResponse({'username': store.meta('username'), 'csrf': csrf})
        response.set_cookie('strimkeep_session', token, httponly=True, samesite='strict',
                            secure=os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() == 'true', max_age=SESSION_SECONDS)
        return response

    @app.get('/api/v1/auth/me')
    async def me(session=Depends(admin)):
        return {'username': store.meta('username'), 'csrf': session['csrf']}

    @app.post('/api/v1/auth/logout', dependencies=[Depends(admin)])
    async def logout(request: Request):
        with store.db:
            store.db.execute('DELETE FROM sessions WHERE hash=?', (digest(request.cookies.get('strimkeep_session', '')),))
        response = JSONResponse({'ok': True})
        response.delete_cookie('strimkeep_session')
        return response

    return admin
