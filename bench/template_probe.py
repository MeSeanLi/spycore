# -*- coding: utf-8 -*-
"""按图找点的代价：搜索面积 × 跳步 × 模板大小。

老包 ``uiautomation 2.0.29`` 没有这个能力（它连截图都没有），所以没有 A/B 行，
只给本层的绝对值 + 一条「要在哪儿停」的结论：整屏逐像素有多贵、什么参数够用。

用法：
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe bench\\template_probe.py
"""
from __future__ import annotations

import argparse
import ctypes
import json
import statistics
import sys
import time
from ctypes import wintypes

sys.path.insert(0, r'D:\ControlCatcher')

from spycore.uiapp import capture, quick          # noqa: E402

TARGET = 'spycore-action-target'
user32 = ctypes.WinDLL('user32', use_last_error=True)


def _hwnd():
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
    if not found:
        raise SystemExit(f'找不到靶窗 {TARGET}（先跑 bench\\action_target.ps1）')
    return found[0]


def _time(fn, reps=3):
    out = []
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t0) * 1000)
    return round(statistics.median(out), 1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=r'D:\DoubaoOut\template_probe.json')
    args = parser.parse_args()

    hwnd = _hwnd()
    with quick.com_apartment():
        window = quick.element_from_handle(hwnd)
        btn = window.find_first(automation_id='BTN')
        btn_rect = btn.rect
        if not btn_rect:
            raise SystemExit('按钮不可见')

    # 整屏搜要有意义，靶窗必须在最前面（截屏只截得到看得见的东西）。
    user32.ShowWindow(hwnd, 9)             # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.4)

    window_shot = capture.grab_window(hwnd)
    template = capture.Template.from_shot(window_shot, btn_rect)
    screen_shot = capture.grab()
    report = {
        'when': time.strftime('%Y-%m-%d %H:%M:%S'),
        'template': f'{template.width}x{template.height}',
        'window': f'{window_shot.width}x{window_shot.height}',
        'screen': f'{screen_shot.width}x{screen_shot.height}',
        'items': {},
    }

    for step in (1, 2, 4):
        report['items'][f'window_step{step}'] = _time(
            lambda step=step: capture.find_image(
                template, shot=window_shot, tolerance=4, min_score=0.98, step=step))

    for step in (4, 8, 16):
        report['items'][f'screen_step{step}'] = _time(
            lambda step=step: capture.find_image(
                template, shot=screen_shot, tolerance=4, min_score=0.98, step=step),
            reps=1)

    # 整屏逐像素（ephemeral：只跑 1 遍，别看着急为奇）
    def screen_exact():
        return capture.find_image(template, shot=screen_shot, tolerance=4,
                                  min_score=0.98, step=1)

    report['items']['screen_step1'] = _time(screen_exact, reps=1)
    hit = screen_exact()
    report['screen_step1_hit'] = None if not hit else {
        'left': hit[0].left, 'top': hit[0].top, 'score': round(hit[0].score, 4),
        'expected_left': btn_rect[0], 'expected_top': btn_rect[1],
        'exact': (hit[0].left, hit[0].top) == (btn_rect[0], btn_rect[1])}

    text = json.dumps(report, ensure_ascii=False, indent=2)
    with open(args.out, 'w', encoding='utf-8') as handle:
        handle.write(text)
    print(text)
    print('已写入', args.out)


if __name__ == '__main__':
    main()
