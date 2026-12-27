# -*- coding: utf-8 -*-
"""公开 API 面的**取数逻辑**（0.3.0 起作为 1.0「API 冻结」的锚）。

放在 `tests/` 而不是 `_team/`，是为了让**发布树**也能跑同一套检查（发布树里有
`tests/` 但没有 `_team/`）。写盘工具 `_team/api_surface.py` 只是这里的薄壳。

判定口径
--------
- 「公开面」= 模块的 `__all__`。0.3.0 起 13 个公开模块都有了显式 `__all__`，
  所以表面是**写下来的**，不是靠 `dir()` 猜的。
- 每个公开名字必须有**一行说明**（docstring 首行；常量取类型的兜底说明也算）。
  没说明的会被 `missing_docs()` 点出来——这就是「每个公开 API 有文档」的机械化检查。
- 快照变了 = 公开面变了。加名字属兼容新增；改/删名字要走弃用流程，并且显式重新
  生成快照，让它出现在同一次提交的 diff 里。
"""
from __future__ import annotations

import importlib
import inspect
import os
import sys

# 参与公开面统计的模块。要加模块必须显式改这张表——不允许「顺带被发现」。
MODULES = [
    'spycore',
    'spycore.uiapp',
    'spycore.uiapp.actions',
    'spycore.uiapp.capture',
    'spycore.uiapp.element',
    'spycore.uiapp.errors',
    'spycore.uiapp.events',
    'spycore.uiapp.input',
    'spycore.uiapp.props',
    'spycore.uiapp.quick',
    'spycore.uiapp.screen',
    'spycore.uiapp.wait',
    'spycore.uiapp.window',
]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAPSHOT = os.path.join(ROOT, 'pkg', 'api_surface.txt')


def _first_line(text) -> str:
    if not text:
        return ''
    for line in str(text).strip().splitlines():
        line = line.strip()
        if line:
            return line
    return ''


def describe(obj) -> str:
    """一行说明：类/函数取 docstring 首行；常量没有 docstring 就用类型兜底并标出来。"""
    line = _first_line(getattr(obj, '__doc__', ''))
    if line:
        return line
    return f'（{type(obj).__name__} 常量/属性，无 docstring）'


def collect() -> tuple[str, list[str]]:
    """返回 (快照文本, 缺说明的名字列表)。"""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    lines: list[str] = []
    missing: list[str] = []
    for mod_name in MODULES:
        mod = importlib.import_module(mod_name)
        names = getattr(mod, '__all__', None)
        if names is None:
            lines.append(f'[{mod_name}] <无 __all__，不算公开面>')
            missing.append(f'{mod_name}.<__all__ 缺失>')
            continue
        lines.append(f'[{mod_name}] {len(names)} 个')
        for name in sorted(names):
            if not hasattr(mod, name):
                lines.append(f'  {name}  <导出了但取不到！>')
                missing.append(f'{mod_name}.{name}')
                continue
            obj = getattr(mod, name)
            desc = describe(obj)
            kind = 'class' if inspect.isclass(obj) else (
                'function' if callable(obj) else 'value')
            if desc.startswith('（'):
                missing.append(f'{mod_name}.{name}')
            lines.append(f'  {name}\t{kind}\t{desc}')
    return '\n'.join(lines) + '\n', missing


def surface_count(snapshot: str) -> int:
    return sum(1 for line in snapshot.splitlines() if line.startswith('  '))
