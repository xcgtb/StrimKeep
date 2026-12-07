"""Consistent backup and restore for StrimKeep.

Backups are a ZIP with a VACUUM INTO snapshot of state.db, the Fernet master
key, and a manifest of sizes/SHA-256. Offline restore verifies a staged
database/key pair before replacing live files. The HTTP verification endpoint
uses the same validation without switching any files.
"""
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import time
import zipfile
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.fernet import Fernet, InvalidToken

from strimkeep import __version__
from strimkeep.domain.fsutil import sync_directory
from strimkeep.persistence.schema_migrations import check_schema_version

REQUIRED_TABLES = ('meta', 'settings', 'organize_jobs', 'organize_items')
RESTORE_FILES = ('data/state.db', 'data/state.db-wal', 'data/state.db-shm',
                 'data/state.db-journal', 'config/master.key')
PENDING = '.restore-pending'


def data_guard(root, *, restoring=False):
    """A separate SQLite file coordinates live Store readers and one offline restore."""
    guard = sqlite3.connect(root / '.restore.lock', timeout=0, check_same_thread=False)
    try:
        guard.execute('BEGIN EXCLUSIVE' if restoring else 'BEGIN')
        # A deferred BEGIN acquires its shared lock on the first actual read.
        guard.execute('SELECT count(*) FROM sqlite_master').fetchone()
        if not restoring and (root / PENDING).exists():
            raise RuntimeError('上次恢复中断。请先停服并重新运行恢复命令。')
    except BaseException as exc:
        guard.close()
        if isinstance(exc, sqlite3.OperationalError) and exc.sqlite_errorcode in (
                sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise RuntimeError('数据目录正在使用。请停止 StrimKeep 服务并等待其他恢复操作结束。') from exc
        raise
    return guard


def write_backup(store, destination):
    """Write a consistent ZIP without loading the SQLite snapshot into memory."""
    tmp_dir = store.root / 'config' / '.backup-tmp'
    tmp_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_dir / ('state-' + secrets.token_hex(6) + '.db')
    try:
        store.db.execute('VACUUM INTO ?', (str(db_path),))
        key_path = store.root / 'config/master.key'
        files = [('state.db', db_path), ('master.key', key_path)]
        manifest = {'created_at': time.time(), 'version': __version__, 'files': []}
        with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for name, path in files:
                digest = hashlib.sha256()
                size = 0
                with path.open('rb') as source, archive.open(name, 'w', force_zip64=True) as output:
                    for chunk in iter(lambda: source.read(1024 * 1024), b''):
                        output.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
                manifest['files'].append({
                    'name': name, 'size': size, 'sha256': digest.hexdigest()})
            archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
    finally:
        db_path.unlink(missing_ok=True)


def create_backup(store):
    """In-memory backup for callers that need a bytes payload."""
    buffer = BytesIO()
    write_backup(store, buffer)
    return buffer.getvalue()


def verify_manifest(archive):
    """Verify every manifest entry; returns the parsed manifest."""
    try:
        manifest = json.loads(archive.read('manifest.json'))
    except (KeyError, TypeError, ValueError):
        raise ValueError('备份缺少有效的 manifest.json。') from None
    entries = manifest.get('files') if isinstance(manifest, dict) else None
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ValueError('备份文件清单无效。')
    names = archive.namelist()
    listed = [e.get('name') for e in entries]
    if (any(not isinstance(name, str) for name in listed) or
            len(set(listed)) != len(listed) or len(set(names)) != len(names) or
            not {'state.db', 'master.key'} <= set(listed)):
        raise ValueError('备份清单必须唯一标识数据库和加密密钥。')
    for entry in entries:
        name = entry.get('name')
        if name not in names:
            raise ValueError('备份缺少文件：%s' % name)
        if archive.getinfo(name).file_size != entry.get('size'):
            raise ValueError('备份文件大小不匹配：%s' % name)
        with archive.open(name) as source:
            digest = hashlib.file_digest(source, 'sha256').hexdigest()
        if digest != entry.get('sha256'):
            raise ValueError('备份文件校验失败：%s' % name)
    return manifest


def _stage_backup(zip_path, staging):
    with zipfile.ZipFile(zip_path) as archive:
        manifest = verify_manifest(archive)
        for name in ('state.db', 'master.key'):
            path = staging / name
            with archive.open(name) as source, path.open('xb') as output:
                path.chmod(0o600)
                shutil.copyfileobj(source, output)
                output.flush()
                os.fsync(output.fileno())
    key = Fernet((staging / 'master.key').read_bytes().strip())
    uri = (staging / 'state.db').resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        integrity = connection.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok':
            raise RuntimeError('恢复后的数据库完整性检查失败：%s' % integrity)
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        missing = [name for name in REQUIRED_TABLES if name not in tables]
        if missing:
            raise RuntimeError('恢复后的数据库缺少表：%s' % ', '.join(missing))
        version = check_schema_version(connection)
        try:
            for (value,) in connection.execute('SELECT value FROM settings'):
                key.decrypt(value.encode())
        except InvalidToken:
            raise ValueError('备份密钥无法解密数据库中的设置。') from None
    return {'manifest': manifest, 'integrity': integrity,
            'schema_version': json.loads(version) if version else None}


def _rollback(root, pending):
    original = json.loads((pending / 'original.json').read_text(encoding='utf-8'))
    for name in RESTORE_FILES:
        live = root / name
        saved = pending / 'old' / live.name
        if os.path.lexists(saved):
            saved.replace(live)
        elif name not in original:
            live.unlink(missing_ok=True)
    for directory in (root / 'config', root / 'data', pending / 'old'):
        sync_directory(directory)


def _finish_restore(root, pending):
    # Removing the undo marker commits the installed (or rolled-back) pair.
    # Only discard the old files once the marker removal is durable.
    (pending / 'original.json').unlink(missing_ok=True)
    sync_directory(pending)
    (pending / 'original.tmp').unlink(missing_ok=True)
    for directory in (pending / 'new', pending / 'old'):
        if directory.is_dir() and not directory.is_symlink():
            for name in RESTORE_FILES:
                (directory / Path(name).name).unlink(missing_ok=True)
            directory.rmdir()
    pending.rmdir()
    sync_directory(root)


def restore_backup(zip_path, target_root, force=False):
    """Offline restore. A durable undo directory protects the multi-file switch."""
    root = Path(target_root)
    root.mkdir(parents=True, exist_ok=True)
    pending = root / PENDING
    with closing(data_guard(root, restoring=True)):
        if pending.exists():
            if (pending / 'original.json').exists():
                _rollback(root, pending)
            _finish_restore(root, pending)
        state = root / 'data/state.db'
        if state.exists() and not force:
            raise FileExistsError('目标已有 state.db；确认覆盖请使用 force=True。')
        pending.mkdir(mode=0o700)
        staging = pending / 'new'
        undo = pending / 'old'
        try:
            staging.mkdir()
            undo.mkdir()
            result = _stage_backup(zip_path, staging)
            for directory in (root / 'config', root / 'data'):
                directory.mkdir(exist_ok=True)
            original = [name for name in RESTORE_FILES if os.path.lexists(root / name)]
            temporary = pending / 'original.tmp'
            with temporary.open('w', encoding='utf-8') as journal:
                json.dump(original, journal)
                journal.flush()
                os.fsync(journal.fileno())
            temporary.replace(pending / 'original.json')
            sync_directory(pending)
            sync_directory(root)
            for name in original:
                live = root / name
                live.replace(undo / live.name)
            sync_directory(undo)
            for name in ('data/state.db', 'config/master.key'):
                live = root / name
                (staging / live.name).replace(live)
            for directory in (root / 'config', root / 'data'):
                sync_directory(directory)
        except BaseException:
            if (pending / 'original.json').exists():
                _rollback(root, pending)
            _finish_restore(root, pending)
            raise
        _finish_restore(root, pending)
    return {**result, 'target': str(target_root)}


def verify_backup(zip_path, temporary_directory):
    with TemporaryDirectory(prefix='strimkeep-verify-', dir=temporary_directory) as target:
        _stage_backup(zip_path, Path(target))


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description='Restore a StrimKeep backup ZIP.')
    parser.add_argument('zip_path')
    parser.add_argument('target_root')
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args(argv)
    result = restore_backup(args.zip_path, args.target_root, force=args.force)
    print('restored:', result['target'])
    print('schema_version:', result['schema_version'])
    print('integrity:', result['integrity'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
