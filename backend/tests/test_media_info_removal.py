"""媒体信息处理已交还主 Emby，本地提取与数据库写入不得恢复。"""

from pathlib import Path

from strimkeep.persistence.schema_migrations import MIGRATIONS, apply
from strimkeep.persistence.store import Store
from test_schema_migrations import fresh_db


def test_media_info_modules_and_runtime_wiring_are_removed():
    root = Path(__file__).resolve().parents[1]
    for name in ('native_media_info.py', 'media_info_api.py', 'media_info_log.py',
                 'media_info_policy.py', 'emby_media_inject.py'):
        assert not (root / 'strimkeep' / name).exists()
    for name, subdir in (('main.py', 'api'), ('worker.py', 'workers'),
                         ('emby.py', 'adapters'), ('sync.py', 'app'), ('organizer.py', 'app')):
        text = (root / 'strimkeep' / subdir / name).read_text(encoding='utf-8')
        assert 'NativeMediaInfo' not in text
        assert 'inject_loop' not in text
        assert 'media_info_api' not in text
    compose = (root.parent / 'docker-compose.yml').read_text(encoding='utf-8')
    assert 'emby_strimkeep' not in compose
    assert 'STRIMKEEP_EMBY_LIBRARY_DB' not in compose


def test_old_media_info_tables_and_settings_are_migrated_without_touching_jobs():
    conn = fresh_db()
    conn.executescript('''
        CREATE TABLE native_media_info_queue(job_id INTEGER, item_id TEXT);
        CREATE TABLE media_info_failures(item_id TEXT);
        INSERT INTO settings VALUES('sync_config','{"emby_media_info":true,"notify_emby":true}');
        INSERT INTO settings VALUES('media_info_master_enabled','true');
        INSERT INTO organize_jobs VALUES(1,'{"job_kind":"strm_sync","state":"completed","metadata_mode":"technical","strm_options":{"emby_media_info":true}}');
        INSERT INTO organize_jobs VALUES(2,'{"job_kind":"strm_sync","state":"queued","metadata_mode":"technical","strm_options":{"emby_media_info":true}}');
    ''')
    applied = apply(conn)
    assert 9 in applied
    assert conn.execute('SELECT config FROM organize_jobs WHERE id=1').fetchone()[0] == '{"job_kind":"strm_sync","state":"completed","metadata_mode":"inherit","strm_options":{}}'
    assert conn.execute('SELECT config FROM organize_jobs WHERE id=2').fetchone()[0] == '{"job_kind":"strm_sync","state":"queued","metadata_mode":"inherit","strm_options":{}}'
    tables = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert 'native_media_info_queue' not in tables
    assert 'media_info_failures' not in tables
    assert conn.execute("SELECT value FROM settings WHERE key='sync_config'").fetchone()[0] == '{"notify_emby":true}'
    assert conn.execute("SELECT 1 FROM settings WHERE key='media_info_master_enabled'").fetchone() is None
    assert MIGRATIONS[-1][0] == 9


def test_new_store_does_not_recreate_retired_tables(tmp_path):
    store = Store(tmp_path / 'data', 'admin', 'test-password-1234')
    try:
        tables = {row[0] for row in store.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert 'native_media_info_queue' not in tables
        assert 'media_info_failures' not in tables
        store.prune()
    finally:
        store.close()
