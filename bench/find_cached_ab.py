# -*- coding: utf-8 -*-
"""同窗口 A/B：「找控件 + 读 7 个属性」这条最常见的流程。

两条口径：
- 便宜路（旧写法）：FindFirst / find_first(cached=False)，然后逐个读属性（每次一次跨进程）。
- 缓存路：FindFirstBuildCache / find_first(cached=True)，7 个属性从元素自带缓存读。

用法（两个解释器各跑一次）：
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe bench\\find_cached_ab.py new
    D:\\DoubaoOut\\venv-orig\\Scripts\\python.exe bench\\find_cached_ab.py old
"""
from __future__ import annotations

import statistics
import sys
import time

NEW = sys.argv[1] == 'new'
TITLE = sys.argv[2] if len(sys.argv) > 2 else 'spycore-action-target'
FIELD = sys.argv[3] if len(sys.argv) > 3 else 'automation_id'
VALUE = sys.argv[4] if len(sys.argv) > 4 else 'BTN'
REPS = 30


def bench(fn, n=REPS):
    fn()
    out = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t0) * 1000)
    return statistics.median(out)


if NEW:
    sys.path.insert(0, r'D:\ControlCatcher')
    from spycore.uiapp import quick                     # noqa: E402

    with quick.com_apartment():
        win = quick.window(TITLE)

        def plain():
            el = win.find_first(**{FIELD: VALUE})
            return (el.name, el.rect, el.control_type, el.class_name,
                    el.is_enabled, el.is_offscreen, el.automation_id)

        def cached():
            el = win.find_first(cached=True, **{FIELD: VALUE})
            return (el.name, el.rect, el.control_type, el.class_name,
                    el.is_enabled, el.is_offscreen, el.automation_id)

        # 交错跑：plain / cached 交替各 10 轮，比值不受机器负载漂移影响太大
        plain();
        cached()
        a_list, b_list = [], []
        for _ in range(10):
            t0 = time.perf_counter(); plain(); a_list.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter(); cached(); b_list.append((time.perf_counter() - t0) * 1000)
        a = statistics.median(a_list)
        b = statistics.median(b_list)
        probe = win.find_first(cached=True, **{FIELD: VALUE})
        live = win.find_first(**{FIELD: VALUE})
        same = (probe is not None and live is not None
                and probe.name == live.name and probe.rect == live.rect)
        print(f'new  便宜路（找 1 次 + 7 属性实时读）  {a:.3f} ms')
        print(f'new  缓存路（FindFirstBuildCache 一次）  {b:.3f} ms')
        print(f'new  两路结果一致 {same} | 比值 {b / a:.3f}（交错 10 轮中位数）')
else:
    import uiautomation as auto                          # noqa: E402

    win = auto.WindowControl(searchDepth=1, Name=TITLE)

    def plain():
        kw = {'AutomationId': VALUE} if FIELD == 'automation_id' else {'Name': VALUE}
        el = win.Control(**kw)
        return (el.Name, el.BoundingRectangle, el.ControlTypeName, el.ClassName,
                el.IsEnabled, el.IsOffscreen, el.AutomationId)

    a = bench(plain)
    print(f'old  找 1 次 + 7 属性实时读  {a:.3f} ms')
