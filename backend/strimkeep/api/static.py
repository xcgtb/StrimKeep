"""前端静态资源挂载（Vite 产物）。"""
import os
from pathlib import Path

from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware


def install_static(app):
    static = Path(os.environ.get('STRIMKEEP_STATIC_DIR', str(Path(__file__).resolve().parents[2] / 'frontend/dist')))
    if static.is_dir():
        app.mount('/', GZipMiddleware(StaticFiles(directory=static, html=True), minimum_size=1024, compresslevel=4), name='frontend')
