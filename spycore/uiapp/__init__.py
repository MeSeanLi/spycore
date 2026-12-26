"""UIA 访问层：直接持 IUIAutomation，不经过 uiautomation 包。

设计边界（三条，按用户 2026-12-24 定的目标）：
1. 高效优先：批量缓存取值，禁止逐属性跨进程读。
2. 结构从简：一个会话、一个 COM 线程、一种元素对象，不做多层包装。
3. 不留兼容包袱：不提供 uiautomation 风格接口，调用方直接改写。

线程约定：本包内所有 COM 对象只在 :class:`UiaSession` 的工作线程上出现；
跨线程只能用纯数据；要「整树建成纯数据」去 :mod:`spycore.uiapi`（工程侧，
不在产品导入图里）。
"""

from __future__ import annotations

from .element import Element
from .errors import (
    UiaAccessDenied,
    UiaCancelled,
    UiaError,
    UiaNotFound,
    UiaPatternUnsupported,
    UiaStale,
    UiaTargetGone,
    UiaTimeout,
    UiaWrongThread,
)
from .events import Event, EventBus, Subscription, event_id_of, wait_for
from .props import PROPERTY_IDS
from .runtime import Runtime

__all__ = [
    'Element',
    'Event',
    'EventBus',
    'PROPERTY_IDS',
    'Runtime',
    'Subscription',
    'UiaAccessDenied',
    'UiaCancelled',
    'UiaError',
    'UiaNotFound',
    'UiaPatternUnsupported',
    'UiaStale',
    'UiaTargetGone',
    'UiaTimeout',
    'UiaWrongThread',
    'event_id_of',
    'wait_for',
]
