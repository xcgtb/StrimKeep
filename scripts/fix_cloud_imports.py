"""把业务层 `from strimkeep.adapters.cloud115 import CloudError/fatal/...` 切到 cloud_errors。

只拆错误/上下文符号（CloudError/fatal/FATAL_CODES/unescape_115_charref/playback_request），
Cloud115 类仍留在 cloud115。用法（backend/ 下）：python ../scripts/fix_cloud_imports.py
"""
import re
from pathlib import Path

ERROR_SYMBOLS = {'CloudError', 'fatal', 'FATAL_CODES', 'unescape_115_charref', 'playback_request'}

RE = re.compile(r'^(?P<indent>\s*)from\s+strimkeep\.adapters\.cloud115\s+import\s+(?P<rest>.+)$')


def rewrite_line(line):
    m = RE.match(line)
    if not m:
        return line
    items = [x.strip() for x in m.group('rest').split(',')]
    errs = [x for x in items if x.split(' as ')[0].strip() in ERROR_SYMBOLS]
    rest = [x for x in items if x not in errs]
    out = []
    if errs:
        out.append('%sfrom strimkeep.adapters.cloud_errors import %s' % (m.group('indent'), ', '.join(errs)))
    if rest:
        out.append('%sfrom strimkeep.adapters.cloud115 import %s' % (m.group('indent'), ', '.join(rest)))
    return ('\n'.join(out) + '\n') if out else line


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
