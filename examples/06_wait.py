"""等待原语：不猜 sleep，用条件等。

跑法::

    python examples/06_wait.py

三个最常用：

- ``wait.wait_until(predicate)`` —— **返回值是 predicate 的返回值本身**（不是耗时），
  所以能直接接住「等到的那个元素」；要量耗时自己包 `time.perf_counter()`。
  开始时先判一次，条件已成立就立刻返回（零睡眠）。
- ``wait.wait_change(read, base)`` / ``wait.wait_value(...)`` —— 这两个**返回秒数**。
- ``wait.window(title)`` —— 等某个标题的窗口出现（点了按钮、新窗口正在弹时用）。

这里的条件用「桌面根还在」这种一定成立的判断，任何机器都能跑通；
`wait.window` 那段等不到靶窗就打印 SKIP。
"""
import time

from spycore.uiapp import quick, wait
from spycore.uiapp.errors import UiaTimeout

quick.warmup()          # 先把 COM 绑定的固定代价付掉，下面的计时才是「等待」本身
with quick.com_apartment():
    started = time.perf_counter()
    got_root = wait.wait_until(lambda: quick.root_element(), timeout=3.0)
    print(f'wait_until 桌面根：{1000 * (time.perf_counter() - started):.1f} ms，'
          f'拿到的是元素（{type(got_root).__name__}），不是耗时')

    started = time.perf_counter()
    try:
        element = wait.window('spycore-bulk-target', timeout=1.5)
        print(f'wait.window 等到了：{element.name}（{1000 * (time.perf_counter() - started):.0f} ms）')
    except UiaTimeout:
        print('SKIP 1.5 秒内没等到 spycore-bulk-target（没开靶窗，属于正常）')

print('OK')
