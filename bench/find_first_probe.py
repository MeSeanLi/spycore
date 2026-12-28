"""复现 WorkBuddy 报的 `find_first(name=)` 1.12× 落后：在本机 Win32 小窗口上逐项拆解。

WorkBuddy 在自建 Win32 靶窗（16 节点）上测出 spycore 54.3 ms vs 老包 48.5 ms（1.12×，
p25~p75 很窄）。同一个数量级说明大头是 provider 自己的搜索耗时，那 12% 是**我们多做的
那部分**。这个脚本把 spycore 的 `find_first` 拆成「建条件 + 一次 FindFirst」两段单独计时，
再和老包 `Control(Name=).Exists(0)` 对照，定位差额出在 provider 调用还是 Python 包装。

跑法：
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\ControlCatcher\\bench\\find_first_probe.py
"""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

sys.path.insert(0, r'D:\ControlCatcher')

_u32 = ctypes.windll.user32
PID_BUTTON_NAME = 'WB INVOKE'


def make_target():
    """一个 3 按钮的 Win32 窗口，标题带唯一串，方便按名字找。"""
    hwnd = _u32.CreateWindowExW(0, 'STATIC', 'spycore-findfirst-probe', 0x10CF0000,
                                60, 60, 360, 200, 0, 0, 0, 0)
    kids = []
    for i, text in enumerate((PID_BUTTON_NAME, 'B2', 'B3')):
        kid = _u32.CreateWindowExW(0, 'BUTTON', text, 0x50010000,
                                   70 + i * 90, 90, 80, 30, hwnd, 0, 0, 0)
        kids.append(kid)
    _u32.ShowWindow(wintypes.HWND(hwnd), 5)
    return int(hwnd), [int(k) for k in kids]


def bench(fn, rounds=8, iters=12):
    """逐轮取中位，再取轮中位：与项目其它基准同口径。"""
    per_round = []
    for r in range(rounds):
        samples = []
        for _ in range(iters):
            t0 = time.perf_counter()
            fn()
            samples.append((time.perf_counter() - t0) * 1000.0)
        samples.sort()
        per_round.append(samples[len(samples) // 2])
    per_round.sort()
    return per_round[len(per_round) // 2]


def main() -> int:
    hwnd, kids = make_target()
    try:
        from spycore.uiapp import quick
        from spycore.uiapp.props import PROPERTY_IDS

        win = quick.element_from_handle(hwnd)
        rt = win._runtime
        print('spycore find_first（无限深）  : %.3f ms' % bench(lambda: win.find_first(name=PID_BUTTON_NAME)))
        print('spycore find_first（depth=1） : %.3f ms' % bench(lambda: win.find_first(name=PID_BUTTON_NAME, depth=1)))
        print('spycore 含重取元素（depth=1） : %.3f ms'
              % bench(lambda: quick.element_from_handle(hwnd).find_first(name=PID_BUTTON_NAME, depth=1)))

        cond = rt.property_condition(PROPERTY_IDS['name'], PID_BUTTON_NAME)
        print('裸 FindFirst(Children, cond)  : %.3f ms'
              % bench(lambda: win._raw.FindFirst(rt.SCOPE_CHILDREN, cond) if hasattr(rt, 'SCOPE_CHILDREN')
                      else win._raw.FindFirst(2, cond)))

        # 老包对照
        try:
            import uiautomation as auto
        except Exception as exc:              # noqa: BLE001 - 没装就只报 spycore
            print('（本 venv 没装 uiautomation，跳过老包对照：%s）' % exc)
            return 0
        auto.SetGlobalSearchTimeout(0)
        old = auto.ControlFromHandle(hwnd)
        print('老包 Control(Name=).Exists(0) : %.3f ms'
              % bench(lambda: old.Control(Name=PID_BUTTON_NAME, searchDepth=1).Exists(0)))
        print('老包 Control(Name=) 无限深     : %.3f ms'
              % bench(lambda: old.Control(Name=PID_BUTTON_NAME).Exists(0)))
        print()
        print('调用计数（判断是不是每条路上都在多打一次往返）：')
        for label, fn in (
            ('spycore depth=1', lambda: win.find_first(name=PID_BUTTON_NAME, depth=1)),
            ('spycore 无限深', lambda: win.find_first(name=PID_BUTTON_NAME)),
        ):
            print('  %-16s -> %r' % (label, getattr(fn(), 'name', None)))
        return 0
    finally:
        for kid in kids:
            _u32.DestroyWindow(wintypes.HWND(kid))
        _u32.DestroyWindow(wintypes.HWND(hwnd))


if __name__ == '__main__':
    raise SystemExit(main())
