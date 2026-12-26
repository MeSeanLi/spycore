# -*- coding: utf-8 -*-
"""0.2.23 动作/取色/截图：单测只用假数据，不动真实鼠标。"""
import os
import tempfile
import unittest
from unittest import mock

from spycore.uiapp import capture as C
from spycore.uiapp import input as I


def make_shot(width=3, height=2):
    """构造一张已知内容的图：每个像素 BGRA = (蓝, 绿, 红, 255)。"""
    data = bytearray()
    for y in range(height):
        for x in range(width):
            data += bytes((x * 10 + 1, y * 10 + 2, x * 7 + 3, 255))   # B, G, R, A
    return C.Shot(width, height, bytes(data), left=100, top=200)


class ShotTests(unittest.TestCase):
    def test_pixel_returns_rgb_not_bgr(self):
        shot = make_shot()
        self.assertEqual(shot.pixel(1, 0), (10, 2, 11))

    def test_color_at_applies_origin(self):
        shot = make_shot()
        self.assertEqual(shot.color_at(101, 200), shot.pixel(1, 0))

    def test_out_of_range_raises(self):
        shot = make_shot()
        with self.assertRaises(IndexError):
            shot.pixel(3, 0)
        with self.assertRaises(IndexError):
            shot.pixel(0, -1)

    def test_to_rgb_is_packed_3_bytes(self):
        shot = make_shot()
        rgb = shot.to_rgb()
        self.assertEqual(len(rgb), shot.width * shot.height * 3)
        self.assertEqual(rgb[:3], bytes(shot.pixel(0, 0)))

    def test_bad_buffer_length_rejected(self):
        with self.assertRaises(ValueError):
            C.Shot(2, 2, b'\x00' * 8)


class BmpTests(unittest.TestCase):
    def test_header_fields(self):
        shot = make_shot(3, 2)
        data = C.bmp_bytes(shot)
        stride = (3 * 3 + 3) & ~3          # 12
        self.assertEqual(data[:2], b'BM')
        self.assertEqual(int.from_bytes(data[2:6], 'little'), len(data))
        self.assertEqual(int.from_bytes(data[10:14], 'little'), 54)
        self.assertEqual(int.from_bytes(data[18:22], 'little'), 3)     # 宽
        self.assertEqual(int.from_bytes(data[22:26], 'little'), 2)     # 高（正=底行在前）
        self.assertEqual(int.from_bytes(data[28:30], 'little'), 24)    # 位深
        self.assertEqual(len(data), 54 + stride * 2)

    def test_bottom_row_written_first_bgr_order(self):
        """BMP 是底行在前、BGR 顺序。写反了图会上下颠倒，肉眼一看就废。"""
        shot = make_shot(1, 2)
        data = C.bmp_bytes(shot)
        first_pixel = data[54:57]
        # y=1 行的像素：B = 1, G = 1*10+2 = 12, R = 3
        self.assertEqual(first_pixel, bytes((1, 12, 3)))

    def test_save_writes_file(self):
        shot = make_shot(2, 2)
        path = os.path.join(tempfile.mkdtemp(), 'shot.bmp')
        size = C.save_bmp(shot, path)
        self.assertEqual(size, os.path.getsize(path))
        with open(path, 'rb') as handle:
            self.assertEqual(handle.read(2), b'BM')


class MouseEventTests(unittest.TestCase):
    """组事件但不发送：用 mock 拦住 _send，检查 flags / mouseData。"""

    def setUp(self):
        patcher = mock.patch.object(I, '_send')
        self.send = patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(setattr, I, 'HUMAN_LIKE', False)

    def test_wheel_up_sends_positive_delta(self):
        I.HUMAN_LIKE = False
        I.wheel(2, x=10, y=20)
        events = self.send.call_args[0]
        flags = [e.u.mi.dwFlags for e in events]
        self.assertIn(I.MOUSEEVENTF_WHEEL, flags)
        wheel_event = [e for e in events if e.u.mi.dwFlags == I.MOUSEEVENTF_WHEEL][0]
        self.assertEqual(wheel_event.u.mi.mouseData, 240)

    def test_wheel_down_wraps_to_unsigned(self):
        I.HUMAN_LIKE = False
        I.wheel(-1)
        event = self.send.call_args[0][0]
        self.assertEqual(event.u.mi.mouseData, (0x100000000 - 120))

    def test_wheel_zero_rejected(self):
        with self.assertRaises(ValueError):
            I.wheel(0)

    def test_horizontal_wheel_flag(self):
        I.HUMAN_LIKE = False
        I.wheel(1, horizontal=True)
        self.assertEqual(self.send.call_args[0][0].u.mi.dwFlags, I.MOUSEEVENTF_HWHEEL)

    def test_middle_click_uses_middle_flags(self):
        I.HUMAN_LIKE = False
        I.click(5, 6, button='middle')
        flags = {e.u.mi.dwFlags for e in self.send.call_args[0]}
        self.assertIn(I.MOUSEEVENTF_MIDDLEDOWN, flags)
        self.assertIn(I.MOUSEEVENTF_MIDDLEUP, flags)

    def test_drag_sends_down_then_up(self):
        I.HUMAN_LIKE = False
        with mock.patch.object(I, 'move_to') as move:
            I.drag((0, 0), (30, 40), steps=2)
        self.assertGreaterEqual(move.call_count, 2)
        # 按下与抬起是两次独立 _send（中间隔了移动），要按调用顺序汇总
        flags = [e.u.mi.dwFlags for call in self.send.call_args_list for e in call[0]]
        self.assertEqual(flags[0], I.MOUSEEVENTF_LEFTDOWN)
        self.assertEqual(flags[-1], I.MOUSEEVENTF_LEFTUP)

    def test_drag_releases_even_if_move_fails(self):
        """中途炸了也必须补「抬起」，否则系统停在左键按住状态。"""
        I.HUMAN_LIKE = False
        with mock.patch.object(I, 'move_to', side_effect=[None, OSError('boom')]):
            with self.assertRaises(OSError):
                I.drag((0, 0), (10, 10), steps=3)
        flags = [e.u.mi.dwFlags for call in self.send.call_args_list for e in call[0]]
        self.assertEqual(flags[-1], I.MOUSEEVENTF_LEFTUP)

    def test_unknown_button_rejected(self):
        with self.assertRaises(ValueError):
            I.drag((0, 0), (1, 1), button='super')

    # --- 0.2.25：WB 第六轮建议-⑤（连续事件被 Win32 合并）---
    def test_drag_step_delay_sleeps_between_steps(self):
        """给了 step_delay 就每段之间停一次，不多不少（steps 次）。"""
        I.HUMAN_LIKE = False
        with mock.patch.object(I, 'move_to'), mock.patch.object(I.time, 'sleep') as sleep:
            I.drag((0, 0), (40, 0), steps=4, step_delay=0.02)
        self.assertEqual(sleep.call_count, 4)
        sleep.assert_called_with(0.02)

    def test_drag_zero_step_delay_never_sleeps(self):
        """默认 0 就是一点不睡——把速度留给调用方决定，别偷偷加延迟。"""
        I.HUMAN_LIKE = False
        with mock.patch.object(I, 'move_to'), mock.patch.object(I.time, 'sleep') as sleep:
            I.drag((0, 0), (40, 0), steps=4)
        self.assertEqual(sleep.call_count, 0)

    def test_drag_negative_step_delay_rejected(self):
        with self.assertRaises(ValueError):
            I.drag((0, 0), (1, 1), step_delay=-0.1)


class PixelColorTests(unittest.TestCase):
    def test_outside_virtual_screen_returns_none(self):
        """屏幕外必须返回 None —— GetPixel 在现代 Windows 上会回白色，靠不住。"""
        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 1920, 1080)), \
                mock.patch.object(I, 'user32') as user32:
            self.assertIsNone(I.pixel_color(-1, 500))
            self.assertIsNone(I.pixel_color(500, 1080))
            user32.GetDC.assert_not_called()

    def test_getdc_failure_returns_none(self):
        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 1920, 1080)), \
                mock.patch.object(I, 'user32') as user32:
            user32.GetDC.return_value = 0
            self.assertIsNone(I.pixel_color(10, 10))

    def test_color_unpacked_as_rgb(self):
        """GDI 的 COLORREF 是 0x00BBGGRR，别顺手当 RGB 用。"""
        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 1920, 1080)), \
                mock.patch.object(I, 'user32') as user32:
            user32.GetDC.return_value = object()
            with mock.patch.object(I, 'gdi32') as gdi32:
                gdi32.GetPixel.return_value = 0x000A0B0C      # R=0x0C, G=0x0B, B=0x0A
                self.assertEqual(I.pixel_color(0, 0), (0x0C, 0x0B, 0x0A))
            user32.ReleaseDC.assert_called_once()

    def test_clr_invalid_still_returns_none(self):
        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 1920, 1080)), \
                mock.patch.object(I, 'user32') as user32:
            user32.GetDC.return_value = object()
            with mock.patch.object(I, 'gdi32') as gdi32:
                gdi32.GetPixel.return_value = 0xFFFFFFFF
                self.assertIsNone(I.pixel_color(1, 1))


if __name__ == '__main__':
    unittest.main()
