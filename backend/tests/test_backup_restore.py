import json
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from strimkeep.app.backup import create_backup, restore_backup, verify_backup
from strimkeep.persistence.store import Store

PASSWORD = 'testpassword123'


def make_store(tmp_path, name='source'):
    return Store(tmp_path / name, 'admin', PASSWORD)


def test_backup_restore_roundtrip(tmp_path):
    store = make_store(tmp_path)
    store.set_meta('restore_probe', {'ok': True})
    store.set_many({'restore_setting': 'value'})
    payload = create_backup(store)
    zip_path = tmp_path / 'backup.zip'
    zip_path.write_bytes(payload)
    target = tmp_path / 'target'
    result = restore_backup(zip_path, target)
    assert result['integrity'] == 'ok'
    restored = Store(target, 'admin', PASSWORD)
    assert restored.meta_json('restore_probe') == {'ok': True}
    assert restored.get('restore_setting') == 'value'
    restored.close()
    store.close()


def test_restore_refuses_overwrite_without_force(tmp_path):
    store = make_store(tmp_path)
    zip_path = tmp_path / 'backup.zip'
    zip_path.write_bytes(create_backup(store))
    target = tmp_path / 'target'
    restore_backup(zip_path, target)
    with pytest.raises(FileExistsError):
        restore_backup(zip_path, target)
    restore_backup(zip_path, target, force=True)
    store.close()


def test_interrupted_restore_preserves_existing_pair(tmp_path, monkeypatch):
    original = make_store(tmp_path, 'target')
    original.set_many({'secret': 'old value'})
    original.close()
    target = tmp_path / 'target'
    files = [target / 'data/state.db', target / 'config/master.key']
    before = [path.read_bytes() for path in files]
    source = make_store(tmp_path)
    archive = tmp_path / 'backup.zip'
    archive.write_bytes(create_backup(source))
    source.close()

    def interrupted(src, dst, *args):
        dst.write(src.read(16))
        raise OSError('simulated disk full')

    monkeypatch.setattr(shutil, 'copyfileobj', interrupted)
    with pytest.raises(OSError, match='disk full'):
        restore_backup(archive, target, force=True)
    assert [path.read_bytes() for path in files] == before


def test_backup_checks_database_key_pair_before_switch(tmp_path):
    store = make_store(tmp_path)
    store.set_many({'secret': 'original'})
    old_key = (store.root / 'config/master.key').read_bytes()
    # A well-formed but mismatched key still passes the ZIP's hash checks.
    from cryptography.fernet import Fernet
    (store.root / 'config/master.key').write_bytes(Fernet.generate_key())
    archive = tmp_path / 'mismatch.zip'
    archive.write_bytes(create_backup(store))
    (store.root / 'config/master.key').write_bytes(old_key)
    store.close()
    with pytest.raises(ValueError, match='无法解密'):
        verify_backup(archive, tmp_path)
    with pytest.raises(ValueError, match='无法解密'):
        restore_backup(archive, store.root, force=True)
    reopened = make_store(tmp_path)
    assert reopened.get('secret') == 'original'
    reopened.close()


def test_live_instances_block_restore_until_both_close(tmp_path):
    first = make_store(tmp_path)
    archive = tmp_path / 'backup.zip'
    archive.write_bytes(create_backup(first))
    second = make_store(tmp_path)
    first.close()
    with pytest.raises(RuntimeError, match='数据目录正在使用'):
        restore_backup(archive, second.root, force=True)
    second.close()
    restore_backup(archive, second.root, force=True)


def test_future_schema_rejected_before_restore(tmp_path):
    store = make_store(tmp_path)
    store.set_meta('migration_version', 99999)
    archive = tmp_path / 'future.zip'
    archive.write_bytes(create_backup(store))
    store.close()
    target = tmp_path / 'target'
    with pytest.raises(RuntimeError, match='数据库版本不兼容'):
        restore_backup(archive, target)
    assert not (target / 'data/state.db').exists()
    assert not (target / 'config/master.key').exists()


def test_failed_key_switch_rolls_back_database_and_key(tmp_path, monkeypatch):
    source = make_store(tmp_path)
    archive = tmp_path / 'backup.zip'
    archive.write_bytes(create_backup(source))
    source.close()
    target = make_store(tmp_path, 'target')
    target.set_many({'marker': 'original'})
    target.close()
    root = target.root
    replace = Path.replace

    def fail_switch(self, dest):
        if self.parent.name == 'new' and dest == root / 'config/master.key':
            raise PermissionError('simulated rename failure')
        return replace(self, dest)

    monkeypatch.setattr(Path, 'replace', fail_switch)
    with pytest.raises(PermissionError, match='rename failure'):
        restore_backup(archive, root, force=True)
    reopened = make_store(tmp_path, 'target')
    assert reopened.get('marker') == 'original'
    reopened.close()


def test_killed_between_database_and_key_is_recoverable(tmp_path):
    source = make_store(tmp_path)
    source.set_many({'marker': 'restored'})
    archive = tmp_path / 'backup.zip'
    archive.write_bytes(create_backup(source))
    source.close()
    old = make_store(tmp_path, 'target')
    old.set_many({'marker': 'original'})
    root = old.root
    old.close()
    files = [root / 'data/state.db', root / 'config/master.key']
    sidecars = [root / 'data' / ('state.db' + suffix) for suffix in ('-wal', '-shm', '-journal')]
    for sidecar in sidecars:
        sidecar.write_bytes(b'previous generation')
    files.extend(sidecars)
    before = [path.read_bytes() for path in files]
    # Exit the subprocess immediately after publishing the new database.
    script = """
import os, sys
from pathlib import Path
from strimkeep.app.backup import restore_backup
archive, root = map(Path, sys.argv[1:])
replace = Path.replace
def interrupt(self, dest):
    result = replace(self, dest)
    if dest == root / 'data/state.db':
        os._exit(73)
    return result
Path.replace = interrupt
restore_backup(archive, root, force=True)
"""
    backend = Path(__file__).resolve().parents[1]
    killed = subprocess.run([sys.executable, '-c', script, str(archive), str(root)], cwd=backend)
    assert killed.returncode == 73
    with pytest.raises(RuntimeError, match='上次恢复中断'):
        make_store(tmp_path, 'target')
    with pytest.raises(FileExistsError):
        restore_backup(archive, root)
    assert [path.read_bytes() for path in files] == before
    restore_backup(archive, root, force=True)
    assert all(not path.exists() for path in sidecars)
    reopened = make_store(tmp_path, 'target')
    assert reopened.get('marker') == 'restored'
    reopened.close()


def test_restore_rejects_tampered_manifest(tmp_path):
    store = make_store(tmp_path)
    payload = create_backup(store)
    bad_path = tmp_path / 'bad.zip'
    with zipfile.ZipFile(BytesIO(payload)) as source, zipfile.ZipFile(bad_path, 'w') as target:
        for name in source.namelist():
            data = source.read(name)
            if name == 'manifest.json':
                manifest = json.loads(data)
                manifest['files'][0]['sha256'] = '0' * 64
                data = json.dumps(manifest).encode()
            target.writestr(name, data)
    with pytest.raises(ValueError, match='校验失败'):
        restore_backup(bad_path, tmp_path / 'target')
    store.close()


def test_set_meta_retries_database_locked(tmp_path):
    store = make_store(tmp_path)
    real = store.db

    class Flaky:
        def __init__(self):
            self.calls = 0

        def __enter__(self):
            return real.__enter__()

        def __exit__(self, *args):
            return real.__exit__(*args)

        def execute(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise sqlite3.OperationalError('database is locked')
            return real.execute(*args, **kwargs)

    flaky = Flaky()
    store.db = flaky
    store.set_meta('retry_probe', 1)
    assert flaky.calls >= 2
    store.db = None
    assert store.meta_json('retry_probe') == 1
    store.close()


def test_store_creates_pre_upgrade_backup(tmp_path):
    from strimkeep import __version__

    root = tmp_path / 'data'
    store = Store(root, 'admin', PASSWORD)
    store.set_meta('last_started_version', '0.0.1')
    store.close()
    reopened = Store(root, 'admin', PASSWORD)
    backups = list((root / 'config' / 'backups').glob('pre-upgrade-*.zip'))
    assert backups
    assert reopened.meta_json('last_started_version') == __version__
    reopened.close()


def test_prune_backups_keeps_newest(tmp_path):
    import os

    directory = tmp_path / 'backups'
    directory.mkdir()
    for index in range(7):
        path = directory / ('pre-upgrade-x-%d.zip' % index)
        path.write_bytes(b'x')
        os.utime(path, (1000 + index, 1000 + index))
    Store._prune_backups(directory, keep=5)
    remaining = sorted(directory.glob('pre-upgrade-*.zip'))
    assert len(remaining) == 5
    assert not (directory / 'pre-upgrade-x-0.zip').exists()

