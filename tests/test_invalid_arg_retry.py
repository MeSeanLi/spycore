# -*- coding: utf-8 -*-
"""``E_INVALIDARG`` 的有界重试：能救的竞态要救，真不支持不许洗白。

WorkBuddy 独立测试 0.2.31 的 H02：``warmup()`` 返回 True 之后，4 线程并发读
桌面根的 ``ControlType``，偶发 ``UiaError(0x80070057)``（12 轮里 1~6 次）。
同一次调用紧接着再要一遍通常就成功，所以只对这一个码做**有界**重试。

同一份判据也会撞上「provider 真不支持读这个属性」—— 那条路重试也没用，
所以必须有一条用例锁住：重试次数用完照样抛，不返回默认值。
"""
import unittest

import comtypes

from spycore.uiapp.element import INVALID_ARG_ATTEMPTS, Element
from spycore.uiapp.errors import UiaStale, is_invalid_arg
from spycore.uiapp.props import PROPERTY_IDS

PID = PROPERTY_IDS['control_type']

E_INVALIDARG = -2147024809          # 0x80070057
E_ELEMENT_NOT_AVAILABLE = -2147220991   # 0x80040201，失效


def _com_error(code):
    return comtypes.COMError(code, 'fake provider error', None)


class FlakyRaw:
    """前 ``failures`` 次读属性抛指定 HRESULT，之后返回正常值。

    属性按名字读（``raw.CurrentControlType`` 这种），所以只拦 ``Current*``：
    别的属性访问照常 AttributeError，免得把测试替身做成了万能对象。

    只拦 ``prop``（默认 ``CurrentControlType``）这一条 —— 早期版本对**任何**
    ``Current*`` 都回 50000，于是 ``NativeWindowHandle`` 也回了 50000 这个
    不存在的句柄，``hwnd_gone`` 把它当「窗口已销毁」，读属性前先抛 ``UiaStale``，
    用例跟着红。真实 provider 对非窗口元素回的是 0，替身不该比真相更离谱。
    """
    def __init__(self, failures, code=E_INVALIDARG, value=50000,
                 prop='CurrentControlType', hwnd=0):
        self.failures = failures
        self.code = code
        self.value = value
        self.prop = prop
        self.hwnd = hwnd
        self.calls = 0

    def __getattr__(self, name):
        if name == 'CurrentNativeWindowHandle':
            return self.hwnd
        if name != self.prop:
            raise AttributeError(name)
        self.calls += 1
        if self.calls <= self.failures:
            raise _com_error(self.code)
        return self.value


class InvalidArgRetryTests(unittest.TestCase):
    def test_transient_invalid_arg_is_retried_and_succeeds(self):
        raw = FlakyRaw(failures=2)
        el = Element(None, raw)
        self.assertEqual(el._read_live(PID), 50000)
        self.assertEqual(raw.calls, 3)          # 第 3 次才成功，没多试

    def test_persistent_invalid_arg_still_raises_after_budget(self):
        raw = FlakyRaw(failures=99)
        el = Element(None, raw)
        with self.assertRaises(Exception) as ctx:
            el._read_live(PID)
        self.assertEqual(raw.calls, INVALID_ARG_ATTEMPTS)
        # 翻译过、不是裸 COMError；并且保留 HRESULT 供归因
        self.assertNotIsInstance(ctx.exception, comtypes.COMError)
        self.assertIn('80070057', str(ctx.exception).lower())

    def test_other_errors_are_not_retried(self):
        raw = FlakyRaw(failures=99, code=E_ELEMENT_NOT_AVAILABLE)
        el = Element(None, raw)
        with self.assertRaises(UiaStale):
            el._read_live(PID)
        self.assertEqual(raw.calls, 1)          # 失效不是竞态，立刻抛

    def test_persistent_failure_message_is_actionable(self):
        """重试用尽后的消息里要写出两种真原因，别只留一个 HRESULT。"""
        raw = FlakyRaw(failures=99)
        el = Element(None, raw)
        with self.assertRaises(Exception) as ctx:
            el._read_live(PID)
        self.assertIn('换长驻线程重试', str(ctx.exception))

    def test_predicate_only_matches_that_one_code(self):
        self.assertTrue(is_invalid_arg(_com_error(E_INVALIDARG)))
        self.assertFalse(is_invalid_arg(_com_error(E_ELEMENT_NOT_AVAILABLE)))


if __name__ == '__main__':
    unittest.main()
