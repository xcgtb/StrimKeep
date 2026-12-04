"""Executed in the new container after its Docker image ID has been checked."""
import json
import os
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen


def check(version, started_at):
    with urlopen('http://127.0.0.1:9000/health/ready', timeout=3) as response:
        ready = json.load(response)
    if ready.get('version') != version:
        raise RuntimeError('就绪接口返回了其他版本')
    if ready.get('status') != 'ready' or ready.get('degraded'):
        raise RuntimeError('服务尚未完全就绪')
    path = Path(os.environ.get('STRIMKEEP_DATA_DIR', '/data')) / 'data/state.db'
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
        row = db.execute("SELECT value FROM meta WHERE key='worker_heartbeat'").fetchone()
    beat = json.loads(row[0]) if row else {}
    if not isinstance(beat, dict):
        raise RuntimeError('缺少 Worker 心跳详情')
    at = float(beat.get('at') or 0)
    now = time.time()
    if not (started_at <= at <= now and now - at < 30
            and beat.get('worker_alive') and beat.get('scheduler_alive') and not beat.get('closing')):
        raise RuntimeError('等待本次启动的 Worker 与调度器心跳')


if __name__ == '__main__':
    expected, stamp = sys.argv[1:]
    started = datetime.fromisoformat(stamp.replace('Z', '+00:00')).timestamp()
    until = time.monotonic() + 120
    while True:
        try:
            check(expected, started)
            break
        except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
            if time.monotonic() >= until:
                raise SystemExit(f'启动验收超时：{exc}') from None
            time.sleep(2)
