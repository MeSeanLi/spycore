"""按图找点真机契约：从靶窗截一块当模板，再在整窗截图里找回来。

真机守两件事：
1. 自己截的图能不能被自己找回来（位置误差 ≤1px）；
2. 纯 Python 逐像素匹配在一块 420x220 的窗口里要多久（给用户一个预期）。

需要靶窗 ``spycore-action-target``，CI 排除 ``*_live.py``。
"""

from __future__ import annotations

import ctypes
import time
import unittest
from ctypes import wintypes

from spycore.uiapp import capture, quick

TARGET = 'spycore-action-target'
user32 = ctypes.WinDLL('user32', use_last_error=True)


def _find_target():
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _extra):
        size = user32.GetWindowTextLengthW(hwnd)
        if size:
            buf = ctypes.create_unicode_buffer(size + 1)
            user32.GetWindowTextW(hwnd, buf, size + 1)
            if buf.value == TARGET:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


HWND = _find_target()


def _shot_or_skip(test, hwnd):
    """截靶窗；窗口被最小化或 provider 画不出内容时跳过。

    真机全量跑的时候别的用例会把靶窗最小化/挪走，PrintWindow 这时可能返回全黑；
    拿全黑图去「找按钮」必然失败 —— 那是环境不具备渲染条件，不是本包的缺陷。
    """
    if user32.IsIconic(hwnd):
        test.skipTest('靶窗被最小化了，PrintWindow 拿不到内容')
    shot = capture.grab_window(hwnd)
    if not any(shot.bgra):
        test.skipTest('PrintWindow 返回全黑（provider 未渲染）')
    return shot

@unittest.skipIf(not HWND, f'没有 {TARGET} 靶窗（先跑 bench/action_target.ps1）')
class FindOnScreenTest(unittest.TestCase):
    def test_button_found_back_on_its_rect(self):
        with quick.com_apartment():
            window = quick.element_from_handle(HWND)
            btn = window.find_first(automation_id='BTN')
            btn_rect = btn.rect
        if not btn_rect:
            self.skipTest('按钮被最小化/不可见')
        shot = _shot_or_skip(self, HWND)
        template = capture.Template.from_shot(shot, btn_rect)
        started = time.perf_counter()
        matches = capture.find_image(template, shot=shot, tolerance=4, min_score=0.98)
        spent = (time.perf_counter() - started) * 1000
        self.assertTrue(matches, f'{shot.width}x{shot.height} 里没找回按钮')
        best = matches[0]
        self.assertLessEqual(abs(best.left - btn_rect[0]), 1, f'左边界误差过大：{best}')
        self.assertLessEqual(abs(best.top - btn_rect[1]), 1, f'上边界误差过大：{best}')
        print(f'\n找回按钮：{shot.width}x{shot.height} 里搜 {template.width}x'
              f'{template.height}，{spent:.0f} ms，score={best.score:.4f}')

    def test_template_saved_and_reloaded(self):
        import os
        import tempfile
        with quick.com_apartment():
            window = quick.element_from_handle(HWND)
            btn = window.find_first(automation_id='BTN')
            btn_rect = btn.rect
        if not btn_rect:
            self.skipTest('按钮不可见')
        shot = _shot_or_skip(self, HWND)
        template = capture.Template.from_shot(shot, btn_rect)
        path = os.path.join(tempfile.mkdtemp(), 'btn.bmp')
        capture.save_bmp(template.to_shot(0, 0), path)
        reloaded = capture.Template.from_bmp(path)
        found = capture.find_image(reloaded, shot=shot, tolerance=4, min_score=0.98)
        self.assertTrue(found, 'BMP 存盘再读回来就找不到了')

    def test_missing_template_returns_empty(self):
        shot = _shot_or_skip(self, HWND)
        # 造一块纯随机色（不存在于窗口里）
        width, height = 12, 8
        pixels = bytearray()
        for index in range(width * height):
            pixels += bytes((index % 251, (index * 7) % 253, (index * 13) % 249, 255))
        noise = capture.Template.from_bytes(width, height, bytes(pixels))
        found = capture.find_image(noise, shot=shot, tolerance=2, min_score=0.99)
        self.assertEqual(found, [])


    def test_find_anywhere_in_region(self):
        with quick.com_apartment():
            window = quick.element_from_handle(HWND)
            btn = window.find_first(automation_id='BTN')
            btn_rect = btn.rect
            window_rect = window.rect
        if not btn_rect or not window_rect:
            self.skipTest('窗口不可见')
        shot = _shot_or_skip(self, HWND)
        template = capture.Template.from_shot(shot, btn_rect)
        started = time.perf_counter()
        found = capture.find_anywhere(template, region=window_rect, tolerance=4,
                                      min_score=0.98)
        spent = (time.perf_counter() - started) * 1000
        self.assertTrue(found, '给 region 也没找到')
        self.assertEqual((found[0].left, found[0].top), (btn_rect[0], btn_rect[1]))
        print(f'\nfind_anywhere(region={window_rect}) 耗时 {spent:.0f} ms')


if __name__ == '__main__':
    unittest.main()
