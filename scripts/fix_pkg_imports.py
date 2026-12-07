"""修复 `from strimkeep import X` 这类「从包直接导入模块」的绝对导入。

分层后模块进入 domain/adapters/persistence/workers/api/app，`from strimkeep import X`
要改成 `from strimkeep.<target> import X`；`__version__` 仍在根包，保持不变。
用法（backend/ 下）：python ../scripts/fix_pkg_imports.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from restructure_layers import MAPPING  # noqa: E402

# 第一阶段已下沉到 domain/ 的叶子模块（restructure_layers 里没有）
DOMAIN_MOVED = {
    'fsutil', 'identity', 'playaddr', 'message_templates', 'leases', 'output_provenance',
    'library_name', 'library_mapping', 'untyped_cleanup', 'network', 'sync_hash_worker',
    'inventory_operations', 'inventory_plans', 'inventory_revision', 'inventory_stale',
    'inventory_unidentified_poster',
}

RE = re.compile(r'^(?P<indent>\s*)from\s+strimkeep\s+import\s+(?P<rest>.+)$')


def rewrite_line(line):
    m = RE.match(line)
    if not m:
        return line
    indent = m.group('indent')
    items = [x.strip() for x in m.group('rest').split(',')]
    root_names = []
    groups = {}
    for it in items:
        if ' as ' in it:
            name, alias = it.split(' as ')
            name, alias = name.strip(), alias.strip()
        else:
            name, alias = it, None
        if name.startswith('__'):
            root_names.append(it)
        elif name in DOMAIN_MOVED:
            groups.setdefault('domain', []).append(it)
        elif name in MAPPING:
            groups.setdefault(MAPPING[name], []).append(it)
        else:
            root_names.append(it)
    out = []
    if root_names:
        out.append('%sfrom strimkeep import %s' % (indent, ', '.join(root_names)))
    for target, its in groups.items():
        out.append('%sfrom strimkeep.%s import %s' % (indent, target, ', '.join(its)))
    return '\n'.join(out) + '\n'


def main():
    files = sorted(Path('strimkeep').rglob('*.py')) + sorted(Path('tests').glob('*.py'))
    count = 0
    for f in files:
        if f.stem == '__init__':
            continue
        text = f.read_text(encoding='utf-8-sig')
        new = ''.join(rewrite_line(l) for l in text.splitlines(keepends=True))
        if new != text:
            f.write_text(new, encoding='utf-8')
            count += 1
    print('rewrote', count, 'files')


if __name__ == '__main__':
    main()
