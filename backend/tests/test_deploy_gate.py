"""Regression checks for the NAS deployment entry point (no Docker daemon needed)."""
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
from io import BytesIO
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
TARGET = 'sha256:' + 'a' * 64
OTHER = 'sha256:' + 'b' * 64
SH = shutil.which('sh') or (r'C:\Program Files\Git\bin\sh.exe' if os.name == 'nt' else 'sh')


@pytest.mark.parametrize('fault,started,verified', [
    ('', True, True),
    ('gate', False, False),
    ('moved-tag', False, False),
    ('wrong-image', False, False),
    ('unready', True, False),
])
def test_only_verified_container_can_start(tmp_path, fault, started, verified):
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    for name in ('deploy.sh', 'image_id.sh', 'deployment_ready.py'):
        shutil.copy(ROOT / 'scripts' / name, scripts)
    (tmp_path / 'docker-compose.yml').write_text('services: {}\n')
    (scripts / 'verify.sh').write_text(
        'echo "verify $1" >> calls\n[ "$1" = "$TARGET" ] && [ "$FAULT" != gate ]\n',
        encoding='utf-8', newline='\n')
    # Only the gate status, container ID, and effective image are simulated.
    docker = tmp_path / 'docker'
    docker.write_text("""#!/bin/sh
echo "$*" >> calls
case "$*" in
    "image inspect --format {{.Id}} -- user:candidate") echo "$TARGET";;
    "image inspect --format {{.Id}} -- registry/test@$TARGET")
        if [ "$FAULT" = moved-tag ]; then echo "$OTHER"; else echo "$TARGET"; fi;;
    "image inspect --format {{if .RepoDigests}}"*) echo "registry/test@$TARGET";;
    "compose config --hash strimkeep") echo stable;;
    "compose config --environment") exit 0;;
    "compose config --images strimkeep") echo "registry/test@$TARGET";;
    "compose ps -a -q strimkeep") if [ -f created ]; then echo new-container; fi;;
    "compose ps -q strimkeep") echo new-container;;
    "compose up --no-start --no-deps --no-build --pull never --force-recreate strimkeep") touch created;;
    "inspect --format {{.Image}} new-container")
        if [ "$FAULT" = wrong-image ]; then echo "$OTHER"; else echo "$TARGET"; fi;;
    "inspect --format {{.State.StartedAt}} new-container") echo '2026-01-01T00:00:00Z';;
    "run --rm --entrypoint python $TARGET -c "*) echo '3.7.9';;
    "start new-container") exit 0;;
    "exec -i new-container python - 3.7.9 "*) cat >/dev/null; [ "$FAULT" != unready ];;
    *) echo "unexpected docker call: $*" >&2; exit 2;;
esac
""", encoding='utf-8', newline='\n')
    docker.chmod(0o755)
    if os.name == 'nt':
        (tmp_path / 'flock').write_bytes(b'#!/bin/sh\nexit 0\n')
    env = {k: v for k, v in os.environ.items() if k not in
           ('COMPOSE_FILE', 'COMPOSE_PATH_SEPARATOR', 'STRIMKEEP_HOME', 'SKIP_VERIFY')}
    env.update(PATH=str(tmp_path) + os.pathsep + env['PATH'], TARGET=TARGET, OTHER=OTHER, FAULT=fault)
    result = subprocess.run([SH, 'scripts/deploy.sh', 'user:candidate'], cwd=tmp_path,
                            capture_output=True, text=True, encoding='utf-8', env=env)
    assert (result.returncode == 0) == verified, result.stderr
    calls = (tmp_path / 'calls').read_text().splitlines()
    assert f'verify {TARGET}' in calls
    assert ('start new-container' in calls) == started
    if fault in ('gate', 'moved-tag'):
        assert not (tmp_path / 'created').exists()
    record, = (tmp_path / '.strimkeep-deploy').glob('*/status')
    expected_phase = {'gate': 'verifying', 'moved-tag': 'pinning', 'wrong-image': 'creating',
                      'unready': 'starting'}
    expected_status = 'ready' if verified else f'failed ({expected_phase[fault]}, exit 1)'
    assert record.read_text().strip() == expected_status


def test_gate_rejects_missing_test_before_running_docker(tmp_path):
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    for name in ('verify.sh', 'image_id.sh'):
        shutil.copy(ROOT / 'scripts' / name, scripts)
    env = dict(os.environ, STRIMKEEP_HOME=str(tmp_path))
    result = subprocess.run([SH, 'scripts/verify.sh', '--check-list'], cwd=tmp_path,
                            capture_output=True, text=True, encoding='utf-8', env=env)
    assert result.returncode != 0
    assert 'tests/test_iteration1.py' in result.stderr


def test_readiness_requires_new_healthy_worker(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('deploy_ready', ROOT / 'scripts/deployment_ready.py')
    ready = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ready)
    monkeypatch.setattr(ready, 'urlopen', lambda *a, **k: BytesIO(b'{"status":"ready","version":"test"}'))
    monkeypatch.setattr(ready.time, 'time', lambda: 105)
    monkeypatch.setenv('STRIMKEEP_DATA_DIR', str(tmp_path))
    (tmp_path / 'data').mkdir()
    db = sqlite3.connect(tmp_path / 'data/state.db')
    try:
        db.execute('CREATE TABLE meta(key, value)')
        def heartbeat(at, alive, scheduler=True, closing=False):
            with db:
                db.execute('DELETE FROM meta')
                db.execute('INSERT INTO meta VALUES(?,?)', ('worker_heartbeat', json.dumps(
                    dict(at=at, worker_alive=alive, scheduler_alive=scheduler, closing=closing))))
        with pytest.raises(RuntimeError, match='心跳'):
            ready.check('test', 100)
        heartbeat(99, True)
        with pytest.raises(RuntimeError, match='心跳'):
            ready.check('test', 100)
        heartbeat(103, False)
        with pytest.raises(RuntimeError, match='心跳'):
            ready.check('test', 100)
        heartbeat(103, True, scheduler=False)
        with pytest.raises(RuntimeError, match='心跳'):
            ready.check('test', 100)
        heartbeat(103, True, closing=True)
        with pytest.raises(RuntimeError, match='心跳'):
            ready.check('test', 100)
        heartbeat(75, True)
        with pytest.raises(RuntimeError, match='心跳'):
            ready.check('test', 70)
        heartbeat(103, True)
        ready.check('test', 100)
        with pytest.raises(RuntimeError, match='版本'):
            ready.check('old', 100)
    finally:
        db.close()
