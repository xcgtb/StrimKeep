"""StrimKeep 后端依赖审计：用 ast 解析真实 import（不误伤 docstring），
输出核心耦合点 / 上帝模块 / 循环依赖 / 叶子模块。

支持 domain/ 子包：领域模块的 canonical 名是 `domain.X`。
用法（在 backend/ 目录下运行）：
    python ../scripts/deps_audit.py
"""
import ast
import collections
import glob
import os

# 收集模块：根目录模块 id = stem；domain 子包模块 id = domain.stem
mods = {}
for f in sorted(glob.glob('strimkeep/*.py')):
    mods[os.path.basename(f)[:-3]] = f
for f in sorted(glob.glob('strimkeep/domain/*.py')):
    mods['domain.' + os.path.basename(f)[:-3]] = f


def target_of(module_path, level, current_id):
    """把一条 import 解析成 canonical 模块 id。"""
    parts = module_path.split('.') if module_path else []
    if level == 0:  # from strimkeep.x / import strimkeep.x
        if parts and parts[0] == 'strimkeep':
            rest = parts[1:]
            if rest and rest[0] == 'domain':
                return 'domain.' + '.'.join(rest[1:])
            return '.'.join(rest) if rest else ''
    else:  # level >= 1: 相对导入
        if parts and parts[0] == 'domain':
            return 'domain.' + '.'.join(parts[1:])
        if current_id.startswith('domain.'):
            return 'domain.' + '.'.join(parts) if parts else 'domain'
        return '.'.join(parts) if parts else ''
    return ''


imports = collections.defaultdict(set)
for cid, f in mods.items():
    tree = ast.parse(open(f, encoding='utf-8-sig').read(), filename=f)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            t = target_of(node.module, node.level, cid)
            if t and t in mods:
                imports[cid].add(t)
        elif isinstance(node, ast.Import):
            for a in node.names:
                t = target_of(a.name, 0, cid)
                if t and t in mods:
                    imports[cid].add(t)

indeg = collections.Counter()
for v in imports.values():
    indeg.update(v)

print('=== 被依赖次数 Top 25 ===')
for m, c in indeg.most_common(25):
    print(f'  {c:3d}  {m}')

print()
print('=== 引入兄弟模块最多的 Top 20（上帝模块）===')
outdeg = {k: len(v) for k, v in imports.items()}
for m, c in sorted(outdeg.items(), key=lambda x: -x[1])[:20]:
    print(f'  {c:3d}  {m}')

print()
print('=== 真实循环依赖（A<->B）===')
pairs = set()
for a in mods:
    for b in imports.get(a, ()):
        if a in imports.get(b, ()) and a < b:
            pairs.add((a, b))
for a, b in sorted(pairs):
    print(f'  {a} <-> {b}')
if not pairs:
    print('  无')

print()
print('=== 纯叶子模块（不 import 任何兄弟）===')
leaves = sorted(m for m in mods if m != '__init__' and m != 'domain.__init__' and not imports.get(m))
print('  ' + ' '.join(leaves))
