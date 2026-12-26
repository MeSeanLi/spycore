# -*- coding: utf-8 -*-
"""同一个窗口上量「枚举直接子级」：新栈 walker 路 vs 老包 GetChildren。"""
from __future__ import annotations

import statistics
import sys
import time

NEW = sys.argv[1] == 'new'
TITLE = 'spycore-action-target'


def bench(fn, n=30):
    fn()
    out = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t0) * 1000)
    return statistics.median(out)


if NEW:
    sys.path.insert(0, r'D:\ControlCatcher')
    from spycore.uiapp import quick              # noqa: E402

    with quick.com_apartment():
        win = quick.window(TITLE)
        kids = win.children()
        print('new children()      %.3f ms  (%d 个)' % (bench(lambda: win.children()), len(kids)))
        print('new find_all(Children) %.3f ms' % bench(
            lambda: win.find_all(scope=0x2), 20))          # SCOPE_CHILDREN=2
else:
    import uiautomation as auto                 # noqa: E402

    win = auto.WindowControl(searchDepth=1, Name=TITLE)
    kids = win.GetChildren()
    print('old GetChildren()   %.3f ms  (%d 个)' % (bench(lambda: win.GetChildren()), len(kids)))
    print('old FindAll(Children)  %.3f ms' % bench(
        lambda: win.FindAll(2, auto.Condition(True)), 20))
