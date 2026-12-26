"""文档准确性：MIGRATION.md 里写到的 spycore 符号必须真的存在。

文档写错 API 名比没文档更糟（用户照抄就报 AttributeError），所以拿测试钉住：
把 MIGRATION.md 里 `quick.xxx` / `actions.xxx` / `input.xxx` / `ctrl.xxx` / `win.xxx`
这几类引用全抓出来，逐个 `hasattr` 校验。
"""
import io
import re
from pathlib import Path

import pytest

from spycore.uiapp import actions, input as input_mod, quick
from spycore.uiapp.element import Element

DOC = Path(__file__).resolve().parent.parent / 'pkg' / 'MIGRATION.md'

MODULES = {'quick': quick, 'actions': actions, 'input': input_mod}
ELEMENT_ALIASES = ('ctrl', 'win', 'el')


def doc_text():
    if not DOC.exists():
        pytest.skip(f'找不到 {DOC}')
    return io.open(DOC, encoding='utf-8').read()


def test_module_refs_exist():
    text = doc_text()
    seen = set()
    bad = []
    for mod, name in re.findall(r'\b(quick|actions|input)\.([a-z_][a-z0-9_]*)', text):
        if (mod, name) in seen:
            continue
        seen.add((mod, name))
        if not hasattr(MODULES[mod], name):
            bad.append(f'{mod}.{name}')
    assert len(seen) >= 20, f'只抓到 {len(seen)} 个模块符号，正则可能没匹配上'
    assert not bad, 'MIGRATION.md 引用了不存在的符号：' + ', '.join(sorted(bad))


def test_element_refs_exist():
    text = doc_text()
    seen = set()
    bad = []
    pattern = r'\b(' + '|'.join(ELEMENT_ALIASES) + r')\.([a-z_][a-z0-9_]*)'
    for alias, name in re.findall(pattern, text):
        if name in seen:
            continue
        seen.add(name)
        if not hasattr(Element, name):
            bad.append(f'{alias}.{name}')
    assert len(seen) >= 10, f'只抓到 {len(seen)} 个 Element 符号，正则可能没匹配上'
    assert not bad, 'MIGRATION.md 引用了 Element 上不存在的成员：' + ', '.join(sorted(bad))


def test_depth_is_documented():
    assert 'depth=1' in doc_text()
