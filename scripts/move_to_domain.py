"""把 backend/strimkeep/ 平铺的领域叶子模块下沉到 domain/ 子包。

只搬「叶子模块」（不 import 任何兄弟模块），因此：
- 被搬的文件自身 import 无需改写；
- 其余文件的 `from .X` / `from strimkeep.X` / `import strimkeep.X` 自动补 `domain.`。

用法（在 backend/ 目录下运行）：
    python ../scripts/move_to_domain.py --dry-run   # 只打印将改动
    python ../scripts/move_to_domain.py             # 真正移动 + 改写
"""
import argparse
import re
import shutil
from pathlib import Path

# 领域叶子模块（纯逻辑、零兄弟依赖），经 scripts/deps_audit.py 的「叶子」清单过滤。
DOMAIN_LEAVES = [
    'fsutil', 'identity', 'playaddr', 'message_templates', 'leases',
    'output_provenance', 'library_name', 'library_mapping', 'untyped_cleanup',
    'network', 'sync_hash_worker', 'inventory_operations', 'inventory_plans',
    'inventory_revision', 'inventory_stale', 'inventory_unidentified_poster',
]

ROOT = Path('strimkeep')
DOMAIN = ROOT / 'domain'

# 行首锚定，避免误伤 docstring 里的示例 import 文本。
_REL = re.compile(r'^(?P<indent>\s*)from\s+\.(?P<rest>[\w.]+)(?P<tail>\s+import\s+)')
_REL_DOT = re.compile(r'^(?P<indent>\s*)from\s+\.\s+import\s+(?P<names>[\w,\s]+)$')
_ABS = re.compile(r'^(?P<indent>\s*)from\s+strimkeep\.(?P<rest>[\w.]+)(?P<tail>\s+import\s+)')
_IMPORT = re.compile(r'^(?P<indent>\s*)import\s+strimkeep\.(?P<rest>[\w.]+)')


def rewrite_line(line, moved):
    m = _REL.match(line)
    if m:
        if m.group('rest').split('.')[0] in moved:
            return '%sfrom .domain.%s%s%s' % (m.group('indent'), m.group('rest'), m.group('tail'), line[m.end():])
        return line
    m = _REL_DOT.match(line)
    if m:
        names = [n.strip() for n in m.group('names').split(',')]
        if all(n in moved for n in names):
            return '%sfrom .domain import %s%s' % (m.group('indent'), m.group('names'), line[m.end():])
        return line
    m = _ABS.match(line)
    if m:
        if m.group('rest').split('.')[0] in moved:
            return '%sfrom strimkeep.domain.%s%s%s' % (m.group('indent'), m.group('rest'), m.group('tail'), line[m.end():])
        return line
    m = _IMPORT.match(line)
    if m:
        if m.group('rest').split('.')[0] in moved:
            return '%simport strimkeep.domain.%s%s' % (m.group('indent'), m.group('rest'), line[m.end():])
        return line
    return line


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    moved = set(DOMAIN_LEAVES)
    actions = [('move', str(ROOT / (m + '.py')), str(DOMAIN / (m + '.py'))) for m in DOMAIN_LEAVES]

    rewrites = []
    for f in sorted(ROOT.glob('*.py')):
        if f.stem in ('__init__',) or f.stem in moved:
            continue
        text = f.read_text(encoding='utf-8-sig')
        new = ''.join(rewrite_line(line, moved) for line in text.splitlines(keepends=True))
        if new != text:
            rewrites.append(str(f))

    if args.dry_run:
        print('DRY RUN：')
        for a in actions:
            print('  move    %s -> %s' % (a[1], a[2]))
        for f in rewrites:
            print('  rewrite %s' % f)
        print('共 %d 个文件移动，%d 个文件改 import' % (len(actions), len(rewrites)))
        return

    DOMAIN.mkdir(exist_ok=True)
    (DOMAIN / '__init__.py').write_text('# 领域纯逻辑层：无 I/O、无 store、无 cloud 依赖。\n', encoding='utf-8')
    for _kind, src, dst in actions:
        shutil.move(src, dst)
    for f in rewrites:
        p = Path(f)
        text = p.read_text(encoding='utf-8-sig')
        new = ''.join(rewrite_line(line, moved) for line in text.splitlines(keepends=True))
        p.write_text(new, encoding='utf-8')
    print('完成：移动 %d，改写 %d' % (len(actions), len(rewrites)))


if __name__ == '__main__':
    main()
