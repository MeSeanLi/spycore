"""等待原语：把「轮询到某个条件成立」收成三个函数。

老包的 ``WaitForExist(control, seconds)`` 是产品里最常用的一个入口，v0.1.0 没给，
包外用户只能自己 ``while True: sleep(0.1)`` —— 于是各处自造的轮询各自有各的
超时、各自的吞异常方式。这里统一成一条：**条件成立返回值，等不到抛
:class:`UiaTimeout`**，绝不返回 ``None`` 让调用方去猜「是没等到还是没写成」。

时钟与 sleep 可注入（``clock`` / ``sleep`` 参数），单测不真睡。
"""

from __future__ import annotations

import time

from .errors import UiaError, UiaTimeout, is_stale
from .props import PROPERTY_IDS, live_value

#: 紧凑轮询（``interval=0``）轮空多少次后开始退避，以及退避两档的睡眠时长。
ZERO_INTERVAL_BACKOFF_AFTER = 50
ZERO_INTERVAL_FIRST_SLEEP = 0.001
ZERO_INTERVAL_MAX_SLEEP = 0.01

#: 判断「元素还活着」用的属性：ControlType 每个元素都有，且是最便宜的一项。
_ALIVE_PID = PROPERTY_IDS['control_type']


def _alive(element) -> bool:
    """元素还连得上吗。

    判据不是「读到值」而是「没抛失效」：某些 provider 会把 ControlType 读成 0，
    那也是活着的元素。只有 ``UiaStale``/``UiaTargetGone`` 这类才判死；
    其它异常（权限、provider 内部失败）继续往上抛 —— 把它们当「不存在」会
    让上层以为控件消失了，从而去重建整棵树，代价远大于报错。
    """
    try:
        live_value(element.raw, _ALIVE_PID)
    except UiaError as exc:
        if is_stale(exc):
            return False
        raise
    return True


def wait_until(predicate, timeout: float = 5.0, interval: float = 0.05, *,
               clock=time.monotonic, sleep=time.sleep, what: str = '条件'):
    """轮询到 ``predicate()`` 为真；超时抛 :class:`UiaTimeout`。

    返回值就是 predicate 的返回值（不吞成 True），所以可以拿它当
    「等到了哪个元素」用：``el = wait_until(lambda: ...find_first(...))``。

    开始时先判一次，``timeout<=0`` 就是「只判一次」。每次睡眠取
    ``interval`` 与「距截止还剩多少」的较小值，不会因为 interval 设得比
    timeout 还大而白等。

    ``interval=0`` 是紧凑轮询：首命中不睡（实测动作生效就在毫秒内，第一次读
    往往就中）。**连续 50 次还没中**说明目标确实慢，这时自动退到 1 ms、10 ms
    两档，避免长时间空转把一个核打满；超时消息里会写明轮询次数，便于判断是
    「等太短」还是「目标没反应」。
    """
    deadline = clock() + max(0.0, float(timeout))
    polls = 0
    while True:
        polls += 1
        result = predicate()
        if result:
            return result
        now = clock()
        left = deadline - now
        if left <= 0:
            raise _timeout(what, now - (deadline - max(0.0, float(timeout))),
                           polls, timeout)
        sleep(min(_pause(interval, polls), left))


def _pause(interval: float, polls: int) -> float:
    """这一次该睡多久。紧凑模式到 50 次开始退避，避免长等待时空转。"""
    interval = float(interval)
    if interval > 0:
        return interval
    if polls < ZERO_INTERVAL_BACKOFF_AFTER:
        return 0.0
    if polls < ZERO_INTERVAL_BACKOFF_AFTER * 4:
        return ZERO_INTERVAL_FIRST_SLEEP
    return ZERO_INTERVAL_MAX_SLEEP


def _timeout(what: str, elapsed: float, polls: int, budget: float) -> UiaTimeout:
    """超时异常：把**实际**等了多久、轮询几次写进消息与属性，不只报配置值。"""
    error = UiaTimeout(
        f'等待{what}超时：实际等 {elapsed:.3f}s（预算 {budget:g}s）/ 轮询 {polls} 次未成立',
        op='wait')
    error.elapsed = elapsed
    error.polls = polls
    return error


def wait_exists(element, timeout: float = 5.0, interval: float = 0.05, *,
                clock=time.monotonic, sleep=time.sleep):
    """等到元素可访问；超时抛 :class:`UiaTimeout`。返回元素本身，便于链式。"""
    wait_until(lambda: _alive(element), timeout, interval,
               clock=clock, sleep=sleep, what='控件出现')
    return element


def wait_gone(element, timeout: float = 5.0, interval: float = 0.05, *,
              clock=time.monotonic, sleep=time.sleep) -> bool:
    """等到元素失效（窗口关闭、列表刷新）；超时抛 :class:`UiaTimeout`。"""
    wait_until(lambda: not _alive(element), timeout, interval,
               clock=clock, sleep=sleep, what='控件消失')
    return True


def wait_change(read, base, timeout: float = 5.0, interval: float = 0.0, *,
                clock=time.monotonic, sleep=time.sleep, what: str = '值变化') -> float:
    """等到 ``read()`` 变得**不等于** ``base``；返回实际等了多久（秒）。

    这是「动作之后怎么等」的正解：动作之前取一次基线，动作之后等它变。

        base = label.name
        actions.apply(button, actions.INVOKE)
        wait.wait_change(lambda: label.name, base)      # 实测约 0.5 ms

    为什么重要：UIA 的 ``Invoke`` / ``Toggle`` / ``SetValue`` 都是异步的，返回时界面
    还没变。老包 ``uiautomation`` 的做法是每个动作末尾硬睡 ``OPERATION_WAIT_TIME``
    = 0.5 s —— 界面快也照睡，界面慢还不够。等一个**便宜的事实**替代猜时长，实测同一
    件事从 503 ms 降到 2.5 ms 级（见 ``bench/action_latency.py`` 与 README
    「动作层可达时间」）。

    ``interval`` 默认 0（紧凑轮询）：读一次缓存属性约 0.15 ms，不会打满 CPU；
    目标进程特别忙时给 ``0.005``~``0.01`` 让出时间片。谓词要便宜，别在里边建整树。
    """
    start = clock()
    wait_until(lambda: read() != base, timeout, interval,
               clock=clock, sleep=sleep, what=what)
    return clock() - start


def wait_value(element, expected, timeout: float = 5.0, interval: float = 0.0, *,
               clock=time.monotonic, sleep=time.sleep) -> float:
    """等到 ``ValuePattern`` 读回等于 ``expected``；返回实际等了多久（秒）。

    写值的配套：``actions.set_value(edit, 'abc')`` 之后调它，而不是 ``sleep(0.1)``。
    """
    want = str(expected)
    start = clock()
    wait_until(lambda: _value(element) == want, timeout, interval,
               clock=clock, sleep=sleep, what=f'值变成 {want!r}')
    return clock() - start


def _value(element) -> str:
    from .actions import get_value
    return get_value(element)

