# -*- coding: utf-8 -*-
"""0.2.33 真机验收：rect / 抓图 / 按点必须与 Win32 物理像素同口径（任何缩放下都成立）。

背景：主屏 125% 时，不感知 DPI 的进程会被虚拟化（1920×1080 报成 1536×864）。
这些用例在当前缩放（100/125/150 都跑过）下断言"我们读的和 Win32 读的一样"，
所以换个缩放值再跑一遍全量，就等于复验了一次 DPI 口径。
"""
import ctypes
import unittest
from ctypes import wintypes

from spycore.uiapp import capture, quick, screen

REQUESTED = 'spycore-action-target'
_u32 = ctypes.windll.user32


def target():
    try:
        return quick.window(REQUESTED)
    except Exception:                                   # noqa: BLE001 - 环境不具备
        return None


def win32_rect(hwnd):
    r = wintypes.RECT()
    _u32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


class RectSameScopeLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.win = target()
        if cls.win is None:
            raise unittest.SkipTest(f'靶窗 {REQUESTED} 不在（bench/action_target.ps1）')

    def test_rect_equals_getwindowrect(self):
        hwnd = self.win.native_window_handle
        self.assertEqual(tuple(self.win.rect), win32_rect(hwnd))

    def test_rect_matches_under_fresh_thread(self):
        """新线程里读（DPI 上下文没被本线程继承）也要同口径。"""
        import threading

        got = {}

        def job():
            try:
                got['rect'] = quick.window(REQUESTED).rect
            except Exception as exc:                    # noqa: BLE001
                got['error'] = repr(exc)

        th = threading.Thread(target=job)
        th.start()
        th.join(30)
        self.assertNotIn('error', got, got.get('error'))
        self.assertEqual(tuple(got['rect']), win32_rect(self.win.native_window_handle))

    def test_grab_window_size_equals_rect_size(self):
        hwnd = self.win.native_window_handle
        rect = self.win.rect
        shot = capture.grab_window(hwnd)
        self.assertEqual((shot.width, shot.height), (rect[2] - rect[0], rect[3] - rect[1]))

    def test_point_hits_button_centre(self):
        btn = self.win.find_first(automation_id='BTN')
        self.assertIsNotNone(btn)
        centre = ((btn.rect[0] + btn.rect[2]) // 2, (btn.rect[1] + btn.rect[3]) // 2)
        hit = quick.element_from_point(*centre)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.automation_id, 'BTN',
                         f'{(centre, hit.automation_id, hit.name)}')


class PinAwarenessTests(unittest.TestCase):
    def test_pin_restore_roundtrip(self):
        token = screen.pin_thread_dpi_awareness()
        try:
            now = _u32.GetThreadDpiAwarenessContext()
            self.assertTrue(_u32.AreDpiAwarenessContextsEqual(now, ctypes.c_void_p(-4)),
                            '钉过之后线程应当是 per-monitor v2')
        finally:
            screen.restore_thread_dpi_awareness(token)

    def test_restore_accepts_none(self):
        screen.restore_thread_dpi_awareness(None)        # 不该抛


if __name__ == '__main__':
    unittest.main()
