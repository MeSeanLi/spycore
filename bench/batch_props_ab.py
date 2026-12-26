# -*- coding: utf-8 -*-
"""批量读属性：列出一层的子级 + 把每个子级的 7 个属性都读一遍。

这是 RPA 里最常见的形状（「把这一层控件都列出来，看谁是什么」）。
两条口径：
- 实时：``children()`` 逐项走 walker，再对每个子级逐项读属性（1 + N + 7N 次跨进程）。
- 缓存：``children(cached=True)`` 走 ``FindAllBuildCache``，属性随元素带回（1 次跨进程）。

交错测量（实时 / 缓存 交替各 10 轮取中位数），避免顺序带来的预热偏差。

用法：
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe bench\\batch_props_ab.py new [窗口名] [层数]
    D:\\DoubaoOut\\venv-orig\\Scripts\\python.exe bench\\batch_props_ab.py old [窗口名] [层数]
"""
from __future__ import annotations

import statistics
import sys
import time

NEW = sys.argv[1] == 'new'
TITLE = sys.argv[2] if len(sys.argv) > 2 else 'spycore-bulk-target'
ROUNDS = 10


def read_all(el):
    return (el.name, el.rect, el.control_type, el.class_name,
            el.is_enabled, el.is_offscreen, el.automation_id)


if NEW:
    sys.path.insert(0, r'D:\ControlCatcher')
    from spycore.uiapp import quick                  # noqa: E402

    with quick.com_apartment():
        win = quick.window(TITLE)
        if win is None:
            raise SystemExit(f'找不到窗口 {TITLE}')

        def plain():
            return [read_all(e) for e in win.children()]

        def cached():
            return [read_all(e) for e in win.children(cached=True)]

        a0, b0 = plain(), cached()
        same = a0 == b0
        a_list, b_list = [], []
        for _ in range(ROUNDS):
            t0 = time.perf_counter(); plain(); a_list.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter(); cached(); b_list.append((time.perf_counter() - t0) * 1000)
        a, b = statistics.median(a_list), statistics.median(b_list)
        print(f'new 子级 {len(a0)} 个 × 7 属性 | 实时 {a:.1f} ms | 缓存 {b:.1f} ms | 比值 {b / a:.3f} | 结果一致 {same}')
else:
    import uiautomation as auto                      # noqa: E402

    win = auto.WindowControl(searchDepth=1, Name=TITLE)

    def old_read(el):
        return (el.Name, el.BoundingRectangle, el.ControlTypeName, el.ClassName,
                el.IsEnabled, el.IsOffscreen, el.AutomationId)

    def plain():
        return [old_read(e) for e in win.GetChildren()]

    a0 = plain()
    a_list = []
    for _ in range(ROUNDS):
        t0 = time.perf_counter(); plain(); a_list.append((time.perf_counter() - t0) * 1000)
    print(f'old 子级 {len(a0)} 个 × 7 属性 | {statistics.median(a_list):.1f} ms')
