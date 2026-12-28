# -*- coding: utf-8 -*-
"""0.8.0 回归：原生窗口/控件被销毁、进程还在时，元素必须判「没了」而不是静默变空。

外部验收 S1-1：Win32 provider 对已销毁的 HWND 不抛 COM 异常，照常回默认值
（名字空串、矩形全零、IsEnabled 真），于是失效被读成「正常但为空」，
``same()`` 回 False、``wait_gone`` 永远等不到。这里用真 HWND 钉住修好之后的口径。
"""
import ctypes
import unittest
from ctypes import wintypes

from spycore.uiapp import quick, wait
from spycore.uiapp.errors import UiaStale

_u32 = ctypes.windll.user32
_k32 = ctypes.windll.kernel32
CLASS = 'STATIC'
TITLE_A = 'spycore-stale-probe-a'
TITLE_B = 'spycore-stale-probe-b'


def make_window(title: str):
    """建一个带真 HWND 的顶层窗口（STATIC 类，跨进程可见）。"""
    hwnd = _u32.CreateWindowExW(
        0, CLASS, title, 0x10000000,          # WS_VISIBLE
        40, 40, 240, 90, 0, 0, 0, 0)
    return int(hwnd or 0)


def destroy(hwnd: int) -> None:
    _u32.DestroyWindow(wintypes.HWND(hwnd))


class HwndDestroyedStaleTests(unittest.TestCase):
    """销毁后：读属性 / same / wait_gone 三条路都要报「失效」。"""

    def setUp(self):
        self.hwnds = []
        self.a = make_window(TITLE_A)
        self.b = make_window(TITLE_B)
        if not self.a or not self.b:
            self.skipTest('CreateWindowEx 失败（无桌面会话？）')
        self.hwnds = [self.a, self.b]

    def tearDown(self):
        for hwnd in self.hwnds:
            if _u32.IsWindow(wintypes.HWND(hwnd)):
                destroy(hwnd)

    def test_property_read_after_destroy_raises_stale(self):
        """读一次拿到真名字，再销毁窗口：同一条读必须抛 UiaStale，不再回空串。"""
        with quick.com_apartment():
            el = quick.element_from_handle(self.a)
            self.assertEqual(el.name, TITLE_A)          # 先读到一次真值
            self.assertTrue(el.rect[2] > el.rect[0])
            destroy(self.a)
            self.hwnds.remove(self.a)
            with self.assertRaises(UiaStale) as ctx:
                el.name
            self.assertIn('已销毁', str(ctx.exception))
            with self.assertRaises(UiaStale):
                el.rect

    def test_same_raises_stale_instead_of_false(self):
        with quick.com_apartment():
            el = quick.element_from_handle(self.a)
            other = quick.element_from_handle(self.b)
            self.assertFalse(el.same(other))            # 两个都活着：不是同一个
            destroy(self.b)
            self.hwnds.remove(self.b)
            with self.assertRaises(UiaStale):
                el.same(other)

    def test_wait_gone_returns_true_after_destroy(self):
        with quick.com_apartment():
            el = quick.element_from_handle(self.a)
            self.assertEqual(el.name, TITLE_A)
            destroy(self.a)
            self.hwnds.remove(self.a)
            self.assertTrue(wait.wait_gone(el, timeout=1.0, interval=0.02))

    def test_bool_property_after_destroy_raises_stale(self):
        """销毁后 provider 仍回 ``IsEnabled=True`` —— 这是个**不空的默认值**。

        0.8.0 只在「读到空值」时才探句柄，于是这条漏了（独立验收第二轮 S1-1'）。
        现在凡「以前读到过值」的属性读，读之前都要问一句还活着吗。
        """
        with quick.com_apartment():
            el = quick.element_from_handle(self.a)
            self.assertTrue(el.is_enabled)              # 先读到一次真值
            destroy(self.a)
            self.hwnds.remove(self.a)
            with self.assertRaises(UiaStale):
                el.is_enabled
            with self.assertRaises(UiaStale):
                el.class_name                           # 换一条属性，判据同样生效

    def test_same_with_itself_raises_stale(self):
        """自己和自己比：``CompareElements`` 对同一个死元素照样回 True。

        以前 ``el.same(el)`` 在一份死引用上给的是一个看着很健康的 True，
        现在判等前先验两边都活着。
        """
        with quick.com_apartment():
            el = quick.element_from_handle(self.a)
            self.assertTrue(el.same(el))                # 活着时自比照常 True
            destroy(self.a)
            self.hwnds.remove(self.a)
            with self.assertRaises(UiaStale):
                el.same(el)


    def test_first_read_after_destroy_without_prior_read_raises(self):
        """拿到元素**一次都没读**就销毁：第一次读也必须报失效（独立验收第二轮 S3-1）。

        0.8.0 的判据挂在「这条属性以前读到过非空值」上，于是这种「先销毁再读第一次」
        会静默回空串。现在读前无条件探一次原生句柄，所以这条路也堵上了。
        """
        with quick.com_apartment():
            el = quick.element_from_handle(self.a)
            destroy(self.a)
            self.hwnds.remove(self.a)
            with self.assertRaises(UiaStale):
                el.name
            with self.assertRaises(UiaStale):
                el.is_enabled


class HwndAliveNoFalsePositiveTests(unittest.TestCase):
    """反向：窗口还在时不许误报失效（空名字的控件也照常返回空串）。"""

    def test_alive_window_empty_name_is_not_stale(self):
        hwnd = make_window('')
        if not hwnd:
            self.skipTest('CreateWindowEx 失败')
        try:
            with quick.com_apartment():
                el = quick.element_from_handle(hwnd)
                self.assertEqual(el.name, '')           # 空名字是合法值，不是失效
                self.assertEqual(el.name, '')           # 连读两次都不许变成异常
                self.assertTrue(wait.wait_exists(el, timeout=0.3, interval=0.02))
        finally:
            destroy(hwnd)


if __name__ == '__main__':
    unittest.main()
