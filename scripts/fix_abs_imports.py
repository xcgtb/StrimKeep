"""把 strimkeep/、strimkeep/domain/、tests/ 里对已下沉模块的绝对引用统一补 domain.。

覆盖 import 语句与字符串字面量（monkeypatch 路径、python -m 子进程目标）。
安全：`strimkeep.domain.X` 不会二次匹配（X 前面是 `domain.`）。
用法（backend/ 下）：python ../scripts/fix_abs_imports.py
"""
import re
from pathlib import Path

MOVED = (
    'fsutil|identity|playaddr|message_templates|leases|output_provenance|'
    'library_name|library_mapping|untyped_cleanup|network|sync_hash_worker|'
    'inventory_operations|inventory_plans|inventory_revision|inventory_stale|'
    'inventory_unidentified_poster'
)

PATTERN = re.compile(r'strimkeep\.(' + MOVED + r')\b')

files = (list(Path('strimkeep').glob('*.py'))
         + list(Path('strimkeep/domain').glob('*.py'))
         + list(Path('tests').glob('*.py')))

count = 0
for f in files:
    text = f.read_text(encoding='utf-8-sig')
    new = PATTERN.sub(r'strimkeep.domain.\1', text)
    if new != text:
        f.write_text(new, encoding='utf-8')
        count += 1
print('rewrote', count, 'files')
