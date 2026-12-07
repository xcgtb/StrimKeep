"""把 strimkeep/ 平铺模块按层下沉到 domain/adapters/store/workers/api/app。

三步：解析相对 import → 绝对目标 import；移动文件；全局 \b 替换字符串引用。
用法（backend/ 目录下）：
    python ../scripts/restructure_layers.py --dry-run
    python ../scripts/restructure_layers.py
"""
import argparse
import re
import shutil
from pathlib import Path

LAYERS = {
    'domain': [
        'audio', 'core', 'fsops', 'intake_policy', 'inventory', 'inventory_audit',
        'inventory_config', 'inventory_partition', 'inventory_preview', 'inventory_rules',
        'inventory_scope', 'inventory_snapshot', 'inventory_sources', 'legacy_1212_quality',
        'media', 'metrics', 'organize_options', 'ports', 'probe', 'quality',
        'recognition_aliases', 'recognition_scorer', 'strm_options', 'unrecognized',
    ],
    'adapters': [
        'cloud115', 'emby', 'emby_adapter', 'emby_connection', 'emby_libraries',
        'emby_proxy', 'library_cover_image', 'library_covers', 'tmdb_client',
        'telegram_bot', 'telegram_security', 'telegram_session', 'webhook_notifier',
    ],
    'persistence': ['store', 'schema_migrations', 'db_worker', 'cache', 'jobs'],
    'workers': ['worker', 'supervisor', 'housekeeping', 'channel_monitor', 'commands', 'cloud_activity'],

    'api': [
        'main', 'channels_api', 'console_api', 'emby_proxy_api', 'explore_api',
        'health_api', 'inventory_api', 'inventory_operations_api', 'offline_api',
        'phase5_api', 'share_api', 'transfer_api',
    ],
    'app': [
        'archive', 'backup', 'cards', 'cleanup', 'deep_delete', 'inventory_cloud_orphans',
        'inventory_delete_adapter', 'inventory_executor', 'inventory_fs', 'inventory_orphans',
        'local_scan', 'login_clients', 'library_roots', 'metadata_files', 'http_guard',
        'notifications', 'organizer', 'outputs', 'rebuild', 'recycle', 'resource_discovery',
        'resource_inbox', 'share_check', 'share_cleanup', 'share_recognition', 'share_service',
        'share_urls', 'subscriptions', 'sync', 'tasks', 'transfer', 'upgrade', 'web_organizer',
    ],
}

MAPPING = {m: d for d, mods in LAYERS.items() for m in mods}
ROOT = Path('strimkeep')

_REL_IMPORT = re.compile(r'^(?P<indent>\s*)from\s+\.\s+import\s+(?P<names>[\w,\s]+)$')
_REL_MOD = re.compile(r'^(?P<indent>\s*)from\s+\.(?P<mod>[\w.]+)\s+import\s+')
_ABS_MOD = re.compile(r'^(?P<indent>\s*)from\s+strimkeep\.(?P<mod>[\w.]+)\s+import\s+')
_ABS_IMPORT = re.compile(r'^(?P<indent>\s*)import\s+strimkeep\.(?P<mod>[\w.]+)')


def resolve(mod, current_dir):
    mod = mod or ''
    if mod == 'domain' or mod.startswith('domain.'):
        return 'strimkeep.' + mod
    first = mod.split('.')[0]
    if first in MAPPING:
        return 'strimkeep.' + MAPPING[first] + '.' + mod
    return ('strimkeep.' + current_dir + '.' + mod) if current_dir else ('strimkeep.' + mod)


def rewrite_line(line, current_dir):
    m = _REL_IMPORT.match(line)
    if m:
        names = [n.strip() for n in m.group('names').split(',')]
        outs = []
        for n in names:
            target = 'domain' if current_dir == 'domain' else MAPPING.get(n, '')
            if target:
                outs.append('%sfrom strimkeep.%s import %s' % (m.group('indent'), target, n))
            else:
                outs.append('%sfrom strimkeep import %s' % (m.group('indent'), n))
        return '\n'.join(outs) + '\n'
    m = _REL_MOD.match(line)
    if m:
        if m.group('mod').startswith('domain'):
            return '%sfrom strimkeep.%s import %s' % (m.group('indent'), m.group('mod'), line[m.end():])
        return '%sfrom %s import %s' % (m.group('indent'), resolve(m.group('mod'), current_dir), line[m.end():])
    m = _ABS_MOD.match(line)
    if m:
        return '%sfrom %s import %s' % (m.group('indent'), resolve(m.group('mod'), current_dir), line[m.end():])
    m = _ABS_IMPORT.match(line)
    if m:
        return '%simport %s%s' % (m.group('indent'), resolve(m.group('mod'), current_dir), line[m.end():])
    return line


def rewrite_file(path, current_dir):
    text = path.read_text(encoding='utf-8-sig')
    return ''.join(rewrite_line(line, current_dir) for line in text.splitlines(keepends=True))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    root_files = {p.stem: p for p in ROOT.glob('*.py') if p.stem != '__init__'}
    to_move = [m for m in MAPPING if m in root_files]
    moves = [str(ROOT / (m + '.py')) + ' -> ' + str(ROOT / MAPPING[m] / (m + '.py')) for m in to_move]

    def collect_changed():
        changed = []
        for p in root_files.values():
            if rewrite_file(p, '') != p.read_text(encoding='utf-8-sig'):
                changed.append(str(p))
        for p in (ROOT / 'domain').glob('*.py'):
            if p.stem != '__init__' and rewrite_file(p, 'domain') != p.read_text(encoding='utf-8-sig'):
                changed.append(str(p))
        for p in Path('tests').glob('*.py'):
            if rewrite_file(p, '') != p.read_text(encoding='utf-8-sig'):
                changed.append(str(p))
        return changed

    if args.dry_run:
        print('DRY RUN：')
        for m in moves:
            print('  move ' + m)
        for f in sorted(collect_changed()):
            print('  rewrite ' + f)
        print('移动 %d，改写 %d' % (len(moves), len(collect_changed())))
        return

    # 1. 移动前改写 import（此刻所有文件仍在 root/domain/tests）
    for p in root_files.values():
        new = rewrite_file(p, '')
        if new != p.read_text(encoding='utf-8-sig'):
            p.write_text(new, encoding='utf-8')
    for p in (ROOT / 'domain').glob('*.py'):
        if p.stem != '__init__':
            new = rewrite_file(p, 'domain')
            if new != p.read_text(encoding='utf-8-sig'):
                p.write_text(new, encoding='utf-8')
    for p in Path('tests').glob('*.py'):
        new = rewrite_file(p, '')
        if new != p.read_text(encoding='utf-8-sig'):
            p.write_text(new, encoding='utf-8')

    # 2. 移动
    for m in to_move:
        dst = ROOT / MAPPING[m]
        dst.mkdir(exist_ok=True)
        if not (dst / '__init__.py').exists():
            (dst / '__init__.py').write_text('# %s 层\n' % MAPPING[m], encoding='utf-8')
        shutil.move(str(ROOT / (m + '.py')), str(dst / (m + '.py')))

    # 3. 字符串引用兜底（递归处理 strimkeep 下所有 .py + tests）
    all_py = sorted(ROOT.rglob('*.py')) + sorted(Path('tests').glob('*.py'))
    for p in all_py:
        if p.stem == '__init__':
            continue
        text = p.read_text(encoding='utf-8-sig')
        new = text
        for m, d in MAPPING.items():
            new = re.sub(r'strimkeep\.' + re.escape(m) + r'\b', 'strimkeep.' + d + '.' + m, new)
        if new != text:
            p.write_text(new, encoding='utf-8')

    print('完成：移动 %d' % len(moves))


if __name__ == '__main__':
    main()
