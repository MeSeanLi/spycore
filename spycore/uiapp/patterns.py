"""UIA Pattern 的官方 ID。

两张表，职责分开，别再混着用：

* :data:`PATTERN_IDS` —— **本程序真的会去取/会展示的那些**（12 条，保序）。
  详情表的「支持模式」按它筛、按它的顺序展示；非快照路径也只对这 12 个
  发 ``GetPattern``。清单越短，逐节点扫模式的往返越少。
* :data:`ALL_PATTERN_IDS` —— **UIA 官方全量 34 条**，只用来做
  ``PatternId -> 名字`` 的反查（日志、诊断、定位符渲染）。不进展示链路。

取值以 ``uiautomation 2.0.29`` 的 ``PatternId`` 类为权威基准逐条核对过
（2026-12-25）。v0.1.0 曾把 ``ScrollItem`` 写成 10009、``Window`` 写成
10016 —— 正好与 ``WindowPattern``/``TransformPattern`` 对调，于是
「支持 Window」会把 Transform 报成 Window，真支持 ScrollItem(10017) 的
控件反而查不到。已修正，并由 ``tests/test_pattern_table.py`` 钉死。
"""

from __future__ import annotations

#: 公开面（0.3.1 起显式声明；改/删要走 README 的弃用流程）。
__all__ = [
    'PATTERN_IDS',
    'pattern_id',
    'pattern_name',
    'interface_name',
]

#: 展示顺序即此顺序（详情表「支持的模式」一行的排列）。
#: 只列真会用到/真会展示的，不是全量。
PATTERN_IDS: dict[str, int] = {
    'Value': 10002,
    'Text': 10014,
    'Invoke': 10000,
    'Toggle': 10015,
    'Selection': 10001,
    'SelectionItem': 10010,
    'ExpandCollapse': 10005,
    'RangeValue': 10003,
    'Scroll': 10004,
    'ScrollItem': 10017,
    'Window': 10009,
    'LegacyIAccessible': 10018,
}

#: UIA 官方全量（UIA_PatternIds）。仅用于 id -> 名字反查，不进展示链路。
ALL_PATTERN_IDS: dict[str, int] = {
    'Invoke': 10000,
    'Selection': 10001,
    'Value': 10002,
    'RangeValue': 10003,
    'Scroll': 10004,
    'ExpandCollapse': 10005,
    'Grid': 10006,
    'GridItem': 10007,
    'MultipleView': 10008,
    'Window': 10009,
    'SelectionItem': 10010,
    'Dock': 10011,
    'Table': 10012,
    'TableItem': 10013,
    'Text': 10014,
    'Toggle': 10015,
    'Transform': 10016,
    'ScrollItem': 10017,
    'LegacyIAccessible': 10018,
    'ItemContainer': 10019,
    'VirtualizedItem': 10020,
    'SynchronizedInput': 10021,
    'ObjectModel': 10022,
    'Annotation': 10023,
    'Text2': 10024,
    'Styles': 10025,
    'Spreadsheet': 10026,
    'SpreadsheetItem': 10027,
    'Transform2': 10028,
    'TextChild': 10029,
    'Drag': 10030,
    'DropTarget': 10031,
    'TextEdit': 10032,
    'CustomNavigation': 10033,
}

#: 动作/模式常用的几个，写成常量便于阅读。
INVOKE = PATTERN_IDS['Invoke']
VALUE = PATTERN_IDS['Value']
TEXT = PATTERN_IDS['Text']
WINDOW = PATTERN_IDS['Window']
EXPAND_COLLAPSE = PATTERN_IDS['ExpandCollapse']
SELECTION_ITEM = PATTERN_IDS['SelectionItem']
LEGACY_IACCESSIBLE = PATTERN_IDS['LegacyIAccessible']

#: pid -> name 反查表（全量）。
_NAME_BY_ID = {pid: name for name, pid in ALL_PATTERN_IDS.items()}

def pattern_name(pattern_id: int) -> str:
    """PatternId -> 名字（全量反查），未知返回空串。"""
    try:
        return _NAME_BY_ID.get(int(pattern_id), '')
    except (TypeError, ValueError):
        return ''

def pattern_id(name: str) -> int:
    """名字 -> PatternId（全量），未知返回 0。"""
    return ALL_PATTERN_IDS.get(str(name), 0)

#: 名字 -> 强类型接口名。默认 ``IUIAutomation<名字>Pattern``，两个「2 代」例外。
_IFACE_NAME = {
    'Text2': 'IUIAutomationTextPattern2',
    'Transform2': 'IUIAutomationTransformPattern2',
}

def interface_name(pattern_id: int) -> str:
    """PatternId -> 强类型接口名（在 ``comtypes.gen.UIAutomationClient`` 里取）。

    为什么必须 QI：``GetCurrentPattern`` 交回的是 ``POINTER(IUnknown)``，
    直接读 ``.Invoke`` / ``.CurrentCanMaximize`` 会抛 ``AttributeError`` ——
    v0.1.0 的所有成品动作都栽在这一步（外部验收 B-3 实测）。
    """
    name = pattern_name(pattern_id)
    if not name:
        return ''
    return _IFACE_NAME.get(name, f'IUIAutomation{name}Pattern')
