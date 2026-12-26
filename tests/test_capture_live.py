# -*- coding: utf-8 -*-
"""0.2.23 截图/取色真机验收：需要靶窗存在，否则 skip。"""
import os
import tempfile
import time
import unittest

from spycore.uiapp import capture as C
from spycore.uiapp import input as I
from spycore.uiapp import quick as Q

REQUESTED = 'spycore-action-target'


def target():
    try:
        return Q.window(REQUESTED)
    except Exception:
        return None


class CaptureLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.win = target()
        if cls.win is None:
            raise unittest.SkipTest(f'靶窗 {REQUESTED} 不在（bench/action_target.ps1）')

    def test_grab_rect_size_matches(self):
        left, top, right, bottom = self.win.rect
        shot = C.grab((left, top, right, bottom))
        self.assertEqual((shot.width, shot.height), (right - left, bottom - top))
        self.assertEqual((shot.left, shot.top), (left, top))
        self.assertEqual(len(shot.bgra), shot.width * shot.height * 4)

    def test_pixel_color_outside_desktop_is_none(self):
        self.assertIsNone(I.pixel_color(-90000, -90000))

    def test_grab_bad_rect_rejected(self):
        with self.assertRaises(ValueError):
            C.grab((100, 100, 100, 300))

    def test_grab_pixel_agrees_with_pixel_color(self):
        """两条取色路径（BitBlt 整块 vs GetPixel 单点）对得上，说明颜色没串通道。"""
        left, top, right, bottom = self.win.rect
        points = [(left + 20, top + 10), (left + (right - left) // 2, top + (bottom - top) // 2),
                  (left + 5, bottom - 6)]
        mismatched = []
        for (x, y) in points:
            shot = C.grab((x, y, x + 1, y + 1))
            from_shot = shot.pixel(0, 0)
            direct = I.pixel_color(x, y)
            if direct is None:
                continue
            if from_shot != direct:
                # 屏幕可能在两次调用间刷新，再取一次，两次都不等才算真不一致
                if C.grab((x, y, x + 1, y + 1)).pixel(0, 0) != I.pixel_color(x, y):
                    mismatched.append((x, y, from_shot, direct))
        self.assertEqual(mismatched, [], f'取色两条路径不一致：{mismatched}')

    def test_grab_window_matches_window_size(self):
        shot = C.grab_window(self.win)
        left, top, right, bottom = self.win.rect
        self.assertEqual((shot.width, shot.height), (right - left, bottom - top))
        colours = {shot.pixel(x, shot.height // 2)
                   for x in range(0, shot.width, max(1, shot.width // 40))}
        self.assertGreater(len(colours), 1, 'PrintWindow 出来是一整块纯色，等于没画上')

    def test_grab_window_accepts_handle(self):
        hwnd = self.win.native_window_handle
        shot = C.grab_window(hwnd)
        self.assertGreater(shot.width, 0)

    def test_grab_window_bad_handle_rejected(self):
        with self.assertRaises((OSError, ValueError)):
            C.grab_window(0)

    def test_save_bmp_roundtrip_on_real_capture(self):
        shot = C.grab_window(self.win)
        path = os.path.join(tempfile.mkdtemp(), 'win.bmp')
        started = time.perf_counter()
        size = C.save_bmp(shot, path)
        cost_ms = (time.perf_counter() - started) * 1000
        self.assertEqual(size, os.path.getsize(path))
        self.assertGreater(size, 54)
        with open(path, 'rb') as handle:
            head = handle.read(54)
        self.assertEqual(head[:2], b'BM')
        self.assertEqual(int.from_bytes(head[18:22], 'little'), shot.width)
        self.assertEqual(int.from_bytes(head[22:26], 'little'), shot.height)
        self.addCleanup(os.remove, path)
        self.assertLess(cost_ms, 5000, f'存 BMP 用了 {cost_ms:.0f} ms，太慢')


class ShotPerfTests(unittest.TestCase):
    """把几个常用口径量出来：整屏截图 / 窗口截图 / 单点取色。"""

    @classmethod
    def setUpClass(cls):
        cls.win = target()
        if cls.win is None:
            raise unittest.SkipTest(f'靶窗 {REQUESTED} 不在')

    def test_measure(self):
        left, top, right, bottom = self.win.rect
        rows = []
        for name, func in (
            ('grab_window', lambda: C.grab_window(self.win)),
            ('grab_rect', lambda: C.grab((left, top, right, bottom))),
            ('pixel_color', lambda: I.pixel_color(left + 10, top + 10)),
        ):
            func()
            samples = []
            for _ in range(5):
                started = time.perf_counter()
                func()
                samples.append((time.perf_counter() - started) * 1000)
            samples.sort()
            rows.append((name, samples[len(samples) // 2], samples[0], samples[-1]))
        print('\n窗口 %dx%d' % (right - left, bottom - top))
        for name, median, low, high in rows:
            print(f'{name:14s} 中位 {median:8.2f} ms  min {low:7.2f}  max {high:8.2f}')


if __name__ == '__main__':
    unittest.main()
