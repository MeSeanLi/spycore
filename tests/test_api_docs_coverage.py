# -*- coding: utf-8 -*-
"""文档覆盖：公开面清单里的每个名字，`pkg/API.md` 里都得有。

1.0 门槛 2 的前半段是「每个公开 API 有文档」。`api_surface.txt` 是**自动生成**的
真值（`_team/api_surface.py` 扫 `__all__` 得出，门禁 `test_api_surface.py` 保证它
和代码一致）；`API.md` 是给人读的同一份清单 —— 只要它俩不是同一批名字，就说明
有人加/删了公开名字却没更新文档。

这里钉三件事：

1. 模块集合一致；
2. 每个模块下的名字集合一致（多一个少一个都红）；
3. 每个可调用对象的摘要非空（空摘要的「文档」等于没写）。
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SURFACE = ROOT / 'pkg' / 'api_surface.txt'
DOC = ROOT / 'pkg' / 'API.md'

MODULE_HEAD = re.compile(r'^\[(?P<name>[\w.]+)\]\s*(?P<count>.+)$')


def parse(text: str) -> dict[str, dict[str, tuple[str, str]]]:
    """`[模块]` 行 + `  名字\\t类别\\t摘要` 行 → {模块: {名字: (类别, 摘要)}}。"""
    out: dict[str, dict[str, tuple[str, str]]] = {}
    current = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        head = MODULE_HEAD.match(line)
        if head:
            current = head.group('name')
            out[current] = {}
            continue
        if current is None:
            continue
        if not line.startswith('  '):
            continue
        body = line.strip()
        if body.startswith('<内部模块'):
            continue
        parts = body.split('\t')
        if len(parts) < 2:
            continue
        name, kind = parts[0], parts[1]
        summary = parts[2] if len(parts) > 2 else ''
        out[current][name] = (kind, summary)
    return out


class DocCoverageTests(unittest.TestCase):
    def setUp(self):
        self.surface = parse(SURFACE.read_text(encoding='utf-8'))
        self.doc = parse(DOC.read_text(encoding='utf-8'))

    def test_modules_match(self):
        missing = sorted(set(self.surface) - set(self.doc))
        extra = sorted(set(self.doc) - set(self.surface))
        self.assertEqual(missing, [], f'API.md 缺模块：{missing}')
        self.assertEqual(extra, [], f'API.md 多出模块：{extra}')

    def test_names_match(self):
        for module, entries in self.surface.items():
            with self.subTest(module=module):
                doc_entries = self.doc.get(module, {})
                self.assertEqual(sorted(entries), sorted(doc_entries),
                                 f'{module} 名字不一致：'
                                 f'缺 {sorted(set(entries) - set(doc_entries))} / '
                                 f'多 {sorted(set(doc_entries) - set(entries))}')

    def test_callables_have_summary(self):
        empty = []
        for module, entries in self.surface.items():
            for name, (kind, summary) in entries.items():
                if kind == 'class' or kind == 'function':
                    if not summary.strip():
                        empty.append(f'{module}.{name}')
        self.assertEqual(empty, [], f'这些公开对象没有文档摘要：{empty}')

    def test_doc_states_it_is_generated(self):
        text = DOC.read_text(encoding='utf-8')
        self.assertIn('_team/api_surface.py', text, 'API.md 没说明它是自动生成的')
        self.assertIn('tests/test_api_surface.py', text, 'API.md 没说明门禁在哪')


if __name__ == '__main__':
    unittest.main()
