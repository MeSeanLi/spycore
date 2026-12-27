# -*- coding: utf-8 -*-
"""公开 API 面的**取数逻辑**（0.3.0 起作为 1.0「API 冻结」的锚）。

放在 `tests/` 而不是 `_team/`，是为了让**发布树**也能跑同一套检查（发布树里有
`tests/` 但没有 `_team/`）。写盘工具 `_team/api_surface.py` 只是这里的薄壳。

判定口径（0.3.1 起改为全包扫描，不再有白名单）
---------------------------------------------
- **模块范围靠发现，不靠手写清单**：从 `spycore` 包根往下遍历所有非下划线开头的
  子包与模块。0.3.0 用的是 13 个模块的白名单，`locator` / `atomic` / `verdict` /
  `uiapi.*` / `runtime` / `patterns` 这些产品真在用的模块因此一直在快照之外——
  等于门禁本身有盲区。本版把这条路堵掉：**新加一个模块不会「顺带被漏掉」**，
  反而会「顺带被要求表态」。
- **每个模块必须显式写 `__all__`**：
  - 有名字 = 对外承诺；
  - 空元组 = 显式的「内部模块，别用」，会出现在快照里但不计入公开名字数。
  没有 `__all__` 的模块直接算缺陷（`missing_docs()` 会点出来）。
- **表面以 `__all__` 为准，不看对象是哪来的**。0.3.0 的取数加过
  `obj.__module__ == 模块名` 的过滤，副作用是**模块级常量（dict / frozenset / int）
  被整类滤掉**——产品在用的属性表、控件类型名映射就这么消失在公开面之外。
- 每个**可调用**公开名字必须有一行说明（docstring 首行）；常量由类型与摘要自动
  描述（如 `dict 常量（12 项）`、`int 常量 = 400`），不要求 docstring。
- 快照变了 = 公开面变了。加名字属兼容新增；改/删名字要走弃用流程，并且显式重新
  生成快照，让它出现在同一次提交的 diff 里。
"""
from __future__ import annotations

import importlib
import inspect
import os
import pkgutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAPSHOT = os.path.join(ROOT, 'pkg', 'api_surface.txt')

#: 包里以 `_` 开头的模块/包一律不进公开面（如 `_typelib` 是 comtypes 现场生成物）。
SKIP_PREFIX = '_'


def _first_line(text) -> str:
    if not text:
        return ''
    for line in str(text).strip().splitlines():
        line = line.strip()
        if line:
            return line
    return ''


def discover_modules() -> list[str]:
    """全包扫描：包根 + 所有非下划线子包里的模块，**不靠白名单**。"""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    root = importlib.import_module('spycore')
    found: list[str] = ['spycore']
    stack: list[tuple[str, object]] = [('spycore', root)]
    while stack:
        pkg_name, pkg = stack.pop()
        for info in pkgutil.iter_modules(pkg.__path__):
            if info.name.startswith(SKIP_PREFIX):
                continue
            full = pkg_name + '.' + info.name
            mod = importlib.import_module(full)
            found.append(full)
            if hasattr(mod, '__path__'):
                stack.append((full, mod))
    return sorted(set(found), key=lambda name: (name.count('.'), name))


def describe(obj) -> str:
    """一行说明：可调用对象取 docstring 首行；常量用类型 + 摘要兜底。"""
    if callable(obj) or inspect.isclass(obj):
        return _first_line(getattr(obj, '__doc__', ''))
    kind = type(obj).__name__
    if isinstance(obj, str):
        return '%s 常量 = %r' % (kind, obj)
    if isinstance(obj, (int, float, bool)):
        return '%s 常量 = %r' % (kind, obj)
    try:
        size = len(obj)
    except TypeError:
        return '%s 常量' % kind
    return '%s 常量（%d 项）' % (kind, size)


def collect() -> tuple[str, list[str]]:
    """返回 (快照文本, 缺说明/缺 `__all__` 的名字列表)。"""
    lines: list[str] = []
    missing: list[str] = []
    for mod_name in discover_modules():
        mod = importlib.import_module(mod_name)
        names = getattr(mod, '__all__', None)
        if names is None:
            lines.append('[%s] <缺显式 __all__>' % mod_name)
            missing.append('%s.<__all__ 缺失>' % mod_name)
            continue
        if not names:
            lines.append('[%s] <内部模块，__all__ 为空>' % mod_name)
            continue
        lines.append('[%s] %d 个' % (mod_name, len(names)))
        for name in sorted(names):
            if not hasattr(mod, name):
                lines.append('  %s  <导出了但取不到！>' % name)
                missing.append('%s.%s' % (mod_name, name))
                continue
            obj = getattr(mod, name)
            desc = describe(obj)
            kind = 'class' if inspect.isclass(obj) else (
                'function' if callable(obj) else 'value')
            if callable(obj) and not desc:
                missing.append('%s.%s' % (mod_name, name))
                desc = '<缺说明>'
            lines.append('  %s\t%s\t%s' % (name, kind, desc))
    return '\n'.join(lines) + '\n', missing


def surface_count(snapshot: str) -> int:
    return sum(1 for line in snapshot.splitlines() if line.startswith('  '))


def module_count(snapshot: str) -> int:
    return sum(1 for line in snapshot.splitlines() if line.startswith('['))


def public_modules(snapshot: str) -> list[str]:
    """快照里带名字的模块（内部模块那行不算）。"""
    out = []
    for line in snapshot.splitlines():
        if not line.startswith('[') or '内部模块' in line or '缺显式' in line:
            continue
        out.append(line[1:line.index(']')])
    return out
