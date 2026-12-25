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
    """
    deadline = clock() + max(0.0, float(timeout))
    while True:
        result = predicate()
        if result:
            return result
        now = clock()
        left = deadline - now
        if left <= 0:
            raise UiaTimeout(f'等待{what}超时（{timeout:g}s）', op='wait')
        sleep(min(float(interval), left))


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
