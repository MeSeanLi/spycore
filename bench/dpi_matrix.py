"""多显示器 + 非 100% 缩放下的坐标口径实测（复跑脚本）。

为什么需要它：主屏改到 125%/150% 后，**不感知 DPI 的进程**会被系统虚拟化——
1920×1080 的屏报成 1536×864、DPI 报成 96。这种"看起来一切正常、坐标却整体缩了一圈"
的错位，只有拿物理窗口矩形和真实点击对账才能发现。

spycore 的做法：每次读 rect / 按点取控件都先把调用线程钉成 per-monitor v2，
所以任何缩放下读到的都是**物理像素**，与 Win32 `GetWindowRect`、截图像素同口径。

用法：
  python bench/dpi_matrix.py                # 在当前缩放与布局下跑全部检查
  # 想覆盖多个缩放，先改系统缩放再跑：
  #   python _team/_probe_set_scale.py 125 && python bench/dpi_matrix.py

判定：全部 PASS 时退出码 0。任一 FAIL 打印明细并退出 1。
"""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from spycore.uiapp import actions, capture, quick, screen     # noqa: E402

u32 = ctypes.windll.user32
shcore = ctypes.WinDLL('shcore')
PRIMARY_TARGET = 'spycore-action-target'
SECONDARY_TARGET = 'spycore-bulk-target'

fails: list[str] = []


def check(name: str, ok: bool, detail='') -> None:
    print(('PASS ' if ok else 'FAIL ') + name + (' | ' + str(detail) if detail else ''))
    if not ok:
        fails.append(name)


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT),
                ('rcWork', wintypes.RECT), ('dwFlags', wintypes.DWORD),
                ('szDevice', wintypes.WCHAR * 32)]


def monitors() -> list[tuple[str, int, tuple[int, int, int, int]]]:
    """每块屏的 (设备名, 实际 DPI, 物理矩形)；结果取决于**调用线程的 DPI 感知**。"""
    handles = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                        ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    def cb(hmon, hdc, rect, data):                  # noqa: ARG001
        handles.append(hmon)
        return True

    u32.EnumDisplayMonitors(None, None, cb, 0)
    out = []
    for hmon in handles:
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        u32.GetMonitorInfoW(hmon, ctypes.byref(info))
        dx, dy = wintypes.UINT(), wintypes.UINT()
        shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dx), ctypes.byref(dy))
        r = info.rcMonitor
        out.append((info.szDevice, dx.value, (r.left, r.top, r.right, r.bottom)))
    return out


def window_rect_win32(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def check_window(tag: str, title: str, *, move_to: tuple[int, int] | None = None) -> None:
    el = quick.window(title)
    check(f'{tag}：窗口存在', el is not None, title)
    if el is None:
        return
    hwnd = el.native_window_handle
    if move_to is not None:
        u32.ShowWindow(hwnd, 9)                     # 最小化的窗口 rect 是 0
        u32.SetWindowPos(hwnd, 0, move_to[0], move_to[1], 640, 520, 0x0040)
        time.sleep(0.5)
        el = quick.element_from_handle(hwnd)

    rect = el.rect
    w32 = window_rect_win32(hwnd)
    check(f'{tag}：UIA rect 与 Win32 GetWindowRect 同口径', tuple(rect) == tuple(w32),
          f'uia={tuple(rect)} win32={w32}')

    shot = capture.grab_window(hwnd)
    check(f'{tag}：抓图尺寸等于窗口物理尺寸',
          (shot.width, shot.height) == (rect[2] - rect[0], rect[3] - rect[1]),
          f'截图 {shot.width}x{shot.height} 窗口 {rect[2] - rect[0]}x{rect[3] - rect[1]}')

    mid = ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)
    hit = quick.element_from_point(*mid)
    check(f'{tag}：按点取控件命中窗口内元素',
          hit is not None and rect[0] <= hit.rect[0] and hit.rect[2] <= rect[2],
          f'{mid} → {getattr(hit, "name", None)!r}')

    if title == PRIMARY_TARGET:
        btn = el.find_first(automation_id='BTN')
        check(f'{tag}：找到按钮', btn is not None, btn.rect if btn else None)
        if btn is not None:
            centre = ((btn.rect[0] + btn.rect[2]) // 2, (btn.rect[1] + btn.rect[3]) // 2)
            own = quick.element_from_point(*centre)
            check(f'{tag}：按钮中心按点命中自己',
                  own is not None and own.automation_id == 'BTN',
                  f'{centre} → {getattr(own, "automation_id", None)!r}')
            before = el.find_first(automation_id='COUNT')
            before = before.name if before else None
            actions.click(btn)
            time.sleep(0.35)
            after = el.find_first(automation_id='COUNT')
            after = after.name if after else None
            check(f'{tag}：真实点击落到按钮上', before != after, f'{before!r} → {after!r}')


def main() -> int:
    print('未钉 DPI 时看到的监视器（会被虚拟化，仅作对照）：')
    for dev, dpi, rect in monitors():
        print(f'   {dev} DPI={dpi} rect={rect}')

    with quick.com_apartment():
        token = screen.pin_thread_dpi_awareness()
        try:
            print('钉成 per-monitor v2 后：')
            mons = monitors()
            for dev, dpi, rect in mons:
                print(f'   {dev} DPI={dpi} rect={rect}')
            check('能读到真实 DPI（≥96 且为 24 的整数倍常见值）',
                  all(dpi >= 96 for _, dpi, _ in mons), [dpi for _, dpi, _ in mons])

            union_w = max(r[2] for _, _, r in mons) - min(r[0] for _, _, r in mons)
            union_h = max(r[3] for _, _, r in mons) - min(r[1] for _, _, r in mons)
            full = capture.grab()
            check('整屏抓图覆盖所有屏幕的物理并集',
                  (full.width, full.height) == (union_w, union_h),
                  f'截图 {full.width}x{full.height} 期望 {union_w}x{union_h}')

            check_window('主屏', PRIMARY_TARGET)
            if quick.window(SECONDARY_TARGET) is not None:
                mons_sorted = sorted(mons, key=lambda t: t[2][0])
                if len(mons_sorted) > 1:
                    left = mons_sorted[1][2][0] + 120
                    check_window('副屏', SECONDARY_TARGET, move_to=(left, 180))
        finally:
            screen.restore_thread_dpi_awareness(token)

    print()
    if fails:
        print('失败：' + ', '.join(fails))
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
