# -*- coding: utf-8 -*-
"""关窗后的 wait 路径：裸 COMError 一律不许冒给调用方。

WorkBuddy 独立测试 0.2.31 的 G02b 现场：provider 关窗后对 ``ControlType`` 回
``E_ACCESSDENIED (0x80070005)``，``wait_gone`` 里冒出来的是
``_ctypes.COMError(-2147024891)`` —— 而同一个元素读 ``name`` 时抛的是
``UiaStale``。同一种失效，两条路径两种异常，调用方没法统一处理。

0.2.32 起 ``wait._alive`` 改走 ``Element._read_live``：失效判定、E_ACCESSDENIED
的反向探测、HRESULT 翻译都在那一条路上，wait 不再有自己的旁路。
"""
import unittest

import comtypes

from spycore.uiapp import wait as W
from spycore.uiapp.element import Element
from spycore.uiapp.errors import UiaAccessDenied, UiaStale

E_ACCESSDENIED = -2147024891           # 0x80070005
E_ELEMENT_NOT_AVAILABLE = -2147220991  # 0x80040201


def _com_error(code):
    return comtypes.COMError(code, 'fake provider error', None)


class DeadRaw:
    """窗口已关的 provider 替身：读什么都回同一个 HRESULT。"""

    def __init__(self, code):
        self.code = code
        self.calls = 0

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        self.calls += 1
        raise _com_error(self.code)

    def GetCurrentPropertyValue(self, pid):
        self.calls += 1
        raise _com_error(self.code)


class DeadElementWaitTests(unittest.TestCase):
    def test_access_denied_becomes_uia_access_denied_not_comerror(self):
        el = Element(None, DeadRaw(E_ACCESSDENIED))
        with self.assertRaises(UiaAccessDenied) as ctx:
            W.wait_gone(el, timeout=0)
        self.assertNotIsInstance(ctx.exception, comtypes.COMError)

    def test_stale_element_counts_as_gone(self):
        el = Element(None, DeadRaw(E_ELEMENT_NOT_AVAILABLE))
        self.assertTrue(W.wait_gone(el, timeout=0))

    def test_wait_exists_propagates_translated_error(self):
        el = Element(None, DeadRaw(E_ACCESSDENIED))
        with self.assertRaises(UiaAccessDenied):
            W.wait_exists(el, timeout=0)

    def test_alive_when_read_succeeds(self):
        class LiveRaw:
            CurrentControlType = 50000

        self.assertTrue(W._alive(Element(None, LiveRaw())))
        self.assertFalse(W._alive(Element(None, DeadRaw(E_ELEMENT_NOT_AVAILABLE))))
        self.assertTrue(isinstance(UiaStale('x', hresult=E_ELEMENT_NOT_AVAILABLE), UiaStale))


if __name__ == '__main__':
    unittest.main()
