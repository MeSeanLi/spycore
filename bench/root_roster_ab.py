# -*- coding: utf-8 -*-
"""桌面名册：「列出所有顶层窗口 + 读前 12 个的 name」到底要多久。

三条口径：
- 老包：``auto.GetRootControl().GetChildren()`` + 逐项 ``Name``（N 次跨进程）。
- 新栈默认：``quick.root_children()`` + 逐项 ``.name``（N+1 次）。
- 新栈缓存：``quick.root_children(cached=True)`` + 逐项 ``.name``（1 次，属性随元素带回）。

用法：
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe bench\\root_roster_ab.py new
    D:\\DoubaoOut\\venv-orig\\Scripts\\python.exe bench\\root_roster_ab.py old
"""
from __future__ import annotations

import statistics
import sys
import time

NEW = sys.argv[1] == 'new'
READ = 12


def bench(fn, n=5):
    fn()
    out = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t0) * 1000)
    return statistics.median(out)


if NEW:
    sys.path.insert(0, r'D:\ControlCatcher')
    from spycore.uiapp import quick                  # noqa: E402

    with quick.com_apartment():
        def plain():
            kids = quick.root_children()
            names = [k.name for k in kids[:READ]]
            return len(kids), names

        def cached():
            kids = quick.root_children(cached=True)
            names = [k.name for k in kids[:READ]]
            return len(kids), names

        a, an = bench(plain), plain()
        b, bn = bench(cached), cached()
        print(f'new 默认（逐项实时）  {a:.2f} ms | 窗口 {an[0]} 个，读 {len(an[1])} 个 name')
        print(f'new 缓存（一次调用）  {b:.2f} ms | 两路口径一致 {an[1] == bn[1]} | 比值 {b / a:.3f}')
else:
    import uiautomation as auto                      # noqa: E402

    def plain():
        kids = auto.GetRootControl().GetChildren()
        names = [k.Name for k in kids[:READ]]
        return len(kids), names

    a, an = bench(plain), plain()
    print(f'old GetChildren + 逐项 Name  {a:.2f} ms | 窗口 {an[0]} 个，读 {len(an[1])} 个 name')
