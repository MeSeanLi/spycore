"""DPI 坐标口径探针：同一台机器、同一窗口，比较「裸 Win32/UIA」与「本库入口」。

为什么要有这个脚本：坐标错位只在非 100% 缩放下出现，而 Windows 没有公开 API
能改每显示器缩放（``SPI_SETLOGICALDPIOVERRIDE`` 在 Win10 上无效、驱动 Settings
下拉框的脚本已因 UI 改版失效）。所以把判据做成可复跑的探针：谁把系统缩放改成
125%，跑一遍就知道本库是否还和物理像素对齐。

跑法：
    python dpi_coords.py                # 不改进程感知，原样量
    python dpi_coords.py unaware        # 先把进程降成 DPI 不感知，模拟老式宿主
    python dpi_coords.py permonitor     # 进程 Per-Monitor V2

判据（125% 下）：
    - ``raw_virtual_screen`` 会比 ``lib_virtual_screen`` 小 1.25 倍 → 说明裸调用被虚拟化
    - ``lib_rect`` 应等于 ``physical_rect``（GetWindowRect 在钉住后读的那份）
    - ``lib_cursor == raw_cursor`` 且等于 ``SetCursorPos`` 的目标点
96 DPI 下三者全等，只能证明「没有回归」，不能证明「修好了」——这一点必须写在
输出里，避免拿 96 DPI 的绿当结论。
"""

from __future__ import annotations

import ctypes
import json
import sys

user32 = ctypes.WinDLL('user32', use_last_error=True)


def set_awareness(mode: str) -> bool:
    if mode == 'none':
        return True
    value = {'unaware': 0, 'system': 1, 'permonitor': 2, 'permonitorv2': -4}[mode]
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_bool
        return bool(user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(value)))
    except (AttributeError, OSError):
        return False


def raw_virtual_screen():
    gsm = user32.GetSystemMetrics
    left, top = gsm(76), gsm(77)
    return left, top, left + gsm(78), top + gsm(79)


def main(argv) -> int:
    mode = argv[1] if len(argv) > 1 else 'none'
    applied = set_awareness(mode)

    from spycore.uiapp import input as input_mod
    from spycore.uiapp import quick, screen
    from spycore.uiapp.element import Element

    report = {'mode': mode, 'set_awareness_ok': applied}

    try:
        if hasattr(user32, 'GetThreadDpiAwarenessContext'):
            ctx = user32.GetThreadDpiAwarenessContext()
            report['awareness_value'] = input_mod.user32.GetAwarenessFromDpiAwarenessContext(ctx)
    except (AttributeError, OSError):
        pass

    report['raw_virtual_screen'] = list(raw_virtual_screen())
    report['lib_virtual_screen'] = list(screen.virtual_bounds())
    report['lib_virtual_screen_wh'] = list(input_mod.virtual_screen())

    window = quick.window('spycore-action-target')
    if window is None:
        report['target'] = 'missing'
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    hwnd = window.native_window_handle
    box = ctypes.wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(box))
    report['raw_window_rect'] = [box.left, box.top, box.right, box.bottom]
    report['lib_rect'] = list(window.rect or ())

    rect = window.rect
    cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    user32.SetCursorPos(cx, cy)
    point = ctypes.wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    report['raw_cursor'] = [point.x, point.y]
    report['lib_cursor'] = list(input_mod.cursor_pos() or ())
    report['target_point'] = [cx, cy]
    report['hit'] = abs(point.x - cx) <= 1 and abs(point.y - cy) <= 1

    equal = (report['raw_virtual_screen'] == report['lib_virtual_screen']
             and report.get('raw_window_rect') == report.get('lib_rect'))
    report['all_equal'] = equal
    report['note'] = ('96 DPI：全等只说明没有回归；要到 125% 才有信号' if equal
                      else '口径不一致——抓这个数')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
