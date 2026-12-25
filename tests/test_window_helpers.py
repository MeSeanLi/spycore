# -*- coding: utf-8 -*-
"""窗口小工具：句柄解析、置前/显示/最小化、取矩形、投递关闭。

``user32`` 全部用替身注入，单测不碰真窗口（真窗口测试在牵挂式冒烟里做）。
"""
import unittest
from unittest import mock

from spycore.uiapp import window as W
from spycore.uiapp.errors import UiaError


class FakeUser32:
    def __init__(self, rect=None, ok=True, title='标题'):
        self.calls = []
        self._rect = rect
        self._ok = ok
        self._title = title

    def SetForegroundWindow(self, hwnd):
        self.calls.append(('SetForegroundWindow', hwnd))
        return self._ok

    def ShowWindow(self, hwnd, cmd):
        self.calls.append(('ShowWindow', hwnd, cmd))
        return 1

    def IsIconic(self, hwnd):
        self.calls.append(('IsIconic', hwnd))
        return self._ok

    def GetWindowRect(self, hwnd, ref):
        self.calls.append(('GetWindowRect', hwnd))
        if self._rect is not None:
            box = ref._obj
            box.left, box.top, box.right, box.bottom = self._rect
        return self._ok

    def GetWindowTextW(self, hwnd, buf, size):
        self.calls.append(('GetWindowTextW', hwnd, size))
        buf.value = self._title
        return len(self._title)

    def PostMessageW(self, hwnd, msg, wparam, lparam):
        self.calls.append(('PostMessageW', hwnd, msg))
        return self._ok


class WithHandle:
    def __init__(self, handle):
        self.native_window_handle = handle


class HwndOf(unittest.TestCase):
    def test_int_passes_through(self):
        self.assertEqual(W.hwnd_of(1234), 1234)

    def test_zero_int_rejected(self):
        with self.assertRaises(UiaError):
            W.hwnd_of(0)

    def test_element_handle_read(self):
        self.assertEqual(W.hwnd_of(WithHandle(4321)), 4321)

    def test_missing_handle_raises(self):
        with self.assertRaises(UiaError):
            W.hwnd_of(WithHandle(None))

    def test_non_window_object_raises(self):
        with self.assertRaises(UiaError):
            W.hwnd_of(object())


class Calls(unittest.TestCase):
    def setUp(self):
        self.fake = FakeUser32()
        patcher = mock.patch.object(W, '_user32', return_value=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_foreground(self):
        self.assertTrue(W.foreground(9))
        self.assertEqual(self.fake.calls, [('SetForegroundWindow', 9)])

    def test_foreground_blocked_returns_false(self):
        fake = FakeUser32(ok=False)
        with mock.patch.object(W, '_user32', return_value=fake):
            self.assertFalse(W.foreground(9))

    def test_show_restores_by_default(self):
        W.show(7)
        self.assertEqual(self.fake.calls, [('ShowWindow', 7, W.SW_RESTORE)])

    def test_show_without_restore(self):
        W.show(7, restore=False)
        self.assertEqual(self.fake.calls, [('ShowWindow', 7, W.SW_SHOW)])

    def test_minimize_and_maximize(self):
        W.minimize(7)
        W.maximize(7)
        self.assertEqual(self.fake.calls,
                         [('ShowWindow', 7, W.SW_MINIMIZE),
                          ('ShowWindow', 7, W.SW_MAXIMIZE)])

    def test_is_minimized(self):
        self.assertTrue(W.is_minimized(7))

    def test_rect_reads_struct(self):
        fake = FakeUser32(rect=(10, 20, 110, 220))
        with mock.patch.object(W, '_user32', return_value=fake):
            self.assertEqual(W.rect(7), (10, 20, 110, 220))

    def test_rect_returns_none_on_failure(self):
        fake = FakeUser32(ok=False)
        with mock.patch.object(W, '_user32', return_value=fake):
            self.assertIsNone(W.rect(7))

    def test_title(self):
        self.assertEqual(W.title(7), '标题')

    def test_close_posts_wm_close(self):
        W.close(7)
        self.assertEqual(self.fake.calls, [('PostMessageW', 7, W.WM_CLOSE)])


if __name__ == '__main__':
    unittest.main()
