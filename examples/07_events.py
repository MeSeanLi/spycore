"""事件：先预热、再订阅，2 秒内没有焦点变化就 SKIP。

跑法::

    python examples/07_events.py

`events.prewarm()` 把「第一次注册事件」的固定开销单独付掉并记账——它是本进程
唯一一次会慢的调用，别让它落进你的计时窗口。之后用 `listen_nowait` 注册，
调用线程不会被冻住。
"""
from spycore.uiapp import events

print('事件名示例:', list(events.EVENT_NAMES.values())[:4], '...')
ms = events.prewarm(timeout=30.0)
print(f'预热带价: {ms:.1f} ms')

bus = events.EventBus()
pending = bus.listen_nowait('FocusChanged')
subscription = None
try:
    subscription = pending.wait(timeout=30.0)
    event = subscription.get(timeout=2.0)
    if event is None:
        print('SKIP 2 秒内没有焦点变化（不动键鼠时很正常）')
    else:
        print(f'收到事件: id={event.event_id} 活跃元素={event.element is not None}')
finally:
    pending.cancel()
    if subscription is not None:
        subscription.close()
    bus.close()

print('OK')
