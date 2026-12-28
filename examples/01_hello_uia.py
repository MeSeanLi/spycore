"""最小可跑：这台机器上的 UIA 通不通，一行就能知道。

跑法::

    python examples/01_hello_uia.py

它干两件事：把类型库与 COM 绑定付掉（`warmup`），再读一次桌面根的 Name。
这两个都成功，后面所有示例都能跑；第一个就失败，问题在环境和权限，不在代码。
"""
from spycore.uiapp import quick

ok = quick.warmup()
print('warmup', ok)

with quick.com_apartment():
    root = quick.root_element()
    data = quick.identify(root)
print('桌面根:', data['name'] or '(无名字)', '| 控件类型:', data['type'])

if not ok:
    raise SystemExit('warmup 失败：先确认不是在无桌面会话里跑（服务/锁屏）')
print('OK')
