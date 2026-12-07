"""StrimKeep 后端依赖审计：用 ast 解析真实 import（不误伤 docstring），
输出核心耦合点 / 上帝模块 / 循环依赖 / 叶子模块。

用法（在 backend/ 目录下运行，或把 glob 路径改成绝对路径）：
    python ../scripts/deps_audit.py
"""
import ast, glob, os, collections


files = sorted(glob.glob('strimkeep/*.py'))
mods = {os.path.basename(f)[:-3]: f for f in files}

imports = collections.defaultdict(set)   # module -> set of imported sibling modules
for name, f in mods.items():
    tree = ast.parse(open(f, encoding='utf-8-sig').read(), filename=f)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level and node.module:
                imports[name].add(node.module.split('.')[0])
            elif not node.level and node.module and node.module.startswith('strimkeep.'):
                imports[name].add(node.module.split('.')[1])
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.startswith('strimkeep.'):
                    imports[name].add(a.name.split('.')[1])

indeg = collections.Counter()
for v in imports.values():
    indeg.update(v)

print('=== 被依赖次数 Top 25（真实 import，核心/耦合点）===')
for m, c in indeg.most_common(25):
    print(f'  {c:3d}  {m}')

print()
print('=== 引入兄弟模块最多的 Top 20（上帝模块）===')
outdeg = {k: len(v) for k, v in imports.items()}
for m, c in sorted(outdeg.items(), key=lambda x: -x[1])[:20]:
    print(f'  {c:3d}  {m}')

print()
print('=== 真实循环依赖（A<->B，双向 import）===')
pairs = set()
for a in mods:
    for b in imports.get(a, ()):
        if a in imports.get(b, ()) and a < b:
            pairs.add((a, b))
for a, b in sorted(pairs):
    print(f'  {a} <-> {b}')

print()
print('=== 纯叶子模块（不 import 任何兄弟模块）===')
leaves = sorted(m for m in mods if m != '__init__' and not imports.get(m))
print('  ' + ' '.join(leaves))
