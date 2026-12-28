"""列顶层窗口：40 ms 内看清桌面上有什么。

跑法::

    python examples/02_top_windows.py

`quick.top_level()` 一次问完每个顶层窗口的身份（纯数据，不带 COM 指针），
适合做「我要操作的那个窗口在不在」的第一道判断。
"""
from spycore.uiapp import quick

items = quick.top_level()
print('顶层窗口数:', len(items))

for item in items[:10]:
    name = (item['name'] or '(无名字)')[:36]
    print(f"  {item['type']:<16} {name}  aid={item['aid']!r}")

if not items:
    raise SystemExit('一个顶层窗口都没看到：先确认这是交互桌面会话')
print('OK')
