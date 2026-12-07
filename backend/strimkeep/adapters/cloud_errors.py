"""Cloud adapter 共享的错误与上下文符号。

业务层（app/api/workers）做错误处理时只依赖这里，不直接 import 具体的
cloud115 实现；新增别的网盘 adapter 时复用同一套错误语义。
"""
from contextvars import ContextVar

from p115client.util import unescape_115_charref


class CloudError(Exception):
    def __init__(self, message: str, code: str = 'CLOUD_UNAVAILABLE', status: int = 502, errno=None):
        super().__init__(message)
        self.code, self.status, self.errno = code, status, errno


# 任务级信号：登录失效与限流必须上抛。下面那些「先吞掉错误、再按目录核对结果」的地方
# 一旦把它们也吞了，真实原因会被核对失败盖成「结果不一致」，还会继续对着 115 撞墙。
FATAL_CODES = ('LOGIN_REQUIRED', 'LOGIN_INVALID', 'RATE_LIMITED')


def fatal(exc):
    return isinstance(exc, CloudError) and exc.code in FATAL_CODES


# 115 播放请求的上下文标记：播放取链走独立连接池、不受普通操作节流限制。
playback_request = ContextVar('115_playback_request', default=False)
