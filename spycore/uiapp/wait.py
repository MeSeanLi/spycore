"""等待原语：把「轮询到某个条件成立」收成三个函数。

老包的 ``WaitForExist(control, seconds)`` 是产品里最常用的一个入口，v0.1.0 没给，
包外用户只能自己 ``while True: sleep(0.1)`` —— 于是各处自造的轮询各自有各的
超时、各自的吞异常方式。这里统一成一条：**条件成立返回值，等不到抛
:class:`UiaTimeout`**，绝不返回 ``None`` 让调用方去猜「是没等到还是没写成」。

时钟与 sleep 可注入（``clock`` / ``sleep`` 参数），单测不真睡。
"""

from __future__ import annotations

import time

from .errors import UiaError, UiaTimeout, classify, is_stale
from .element import hwnd_gone
from .props import PROPERTY_IDS, live_value

#: 紧凑轮询（``interval=0``）轮空多少次后开始退避，以及退避两档的睡眠时长。
ZERO_INTERVAL_BACKOFF_AFTER = 50
ZERO_INTERVAL_FIRST_SLEEP = 0.001
ZERO_INTERVAL_MAX_SLEEP = 0.01

#: 判断「元素还活着」用的属性：ControlType 每个元素都有，且是最便宜的一项。
_ALIVE_PID = PROPERTY_IDS['control_type']




__all__ = [
    'find_first',
    'run_with_deadline',
    'wait_change',
    'wait_exists',
    'wait_gone',
    'wait_until',
    'wait_value',
    'window',
]

def _alive(element) -> bool:
    """元素还连得上吗。

    判据不是「读到值」而是「没抛失效」：某些 provider 会把 ControlType 读成 0，
    那也是活着的元素。只有 ``UiaStale``/``UiaTargetGone`` 这类才判死；
    其它异常（权限、provider 内部失败）继续往上抛 —— 把它们当「不存在」会
    让上层以为控件消失了，从而去重建整棵树，代价远大于报错。
    """
    try:
        try:
            reader = element._read_live
        except AttributeError:              # 鸭子类型的替身对象：退回裸读
            reader = None
        if reader is not None:
            # 走 Element 自己的读路径：那里已经把 E_ACCESSDENIED 的反向探测
            # （_looks_dead）、失效判定和 HRESULT 翻译都做完了。绕开它直接读
            # raw 会把裸 COMError 漏给调用方（WorkBuddy 独立测试 0.2.31 的 G02b：
            # wait_gone 抛 _ctypes.COMError -2147484891，而同元素读 name 正确抛 UiaStale）。
            reader(_ALIVE_PID)
        else:
            live_value(element.raw, _ALIVE_PID)
    except UiaError as exc:
        if is_stale(exc):
            return False
        raise
    except Exception as exc:                 # noqa: BLE001 - 兜底：任何裸 COM 异常都要翻译
        translated = classify(exc, op='wait', detail='探测元素是否还活着（ControlType）')
        if is_stale(translated):
            return False
        raise translated from exc
    # 属性读得动，不等于元素还在：Win32 provider 对已销毁的 HWND 照常回默认值
    # （外部验收 S1-1）。轮询本来就在等，多探一次原生句柄不亏。
    try:
        if hwnd_gone(element):
            return False
    except Exception:                        # noqa: BLE001 - 探不动按「没证据」算
        pass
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


def run_with_deadline(call, timeout: float = 5.0, *, what: str = '调用',
                      clock=time.monotonic):
    """在守护线程里执行 ``call()``，到点就抛 :class:`UiaTimeout` —— **硬**截止。

    为什么需要它：``wait_until`` 的 ``timeout`` 是**软**预算，它只控制「我什么时候
    不再等」，控制不了「已经发出去的那次调用什么时候返回」。实测同一台机器：
    预算 0.6 s 的整树搜索真正返回用了 1.063 s；某项 0.8 s 预算跑了 6.029 s
    （provider 在目标端排队）。这类调用挂在 UI 线程上，界面就是卡住的。

    这条路径把 ``call`` 放进一个 daemon 线程，调用方只用
    ``threading.Event.wait(timeout)`` 等；到点立刻抛 ``UiaTimeout`` 返回给上层。

    代价与边界（务必知道）：

    - 后台那次 COM 调用**不会被取消**，它自己跑完就结束；daemon 线程不会拦进程退出。
    - COM 对象有 apartment 约束：``call`` 里拿到的 ``Runtime`` 必须在**它自己的线程**
      里构造（``with thread_runtime() as rt: ...``），不能闭包捕获调用方线程的
      ``Element`` —— 那是跨 apartment 使用，会抛 ``UiaWrongThread`` 或直接崩。
    - 因此它适合**重来一次也无副作用**的读操作（等窗口出现、取整树、读一批属性）；
      动作类（已经点下去了）不要用它包，超时返回时点击仍在后台发生。

    用法::

        from spycore.uiapp.runtime import thread_runtime
        from spycore.uiapp.wait import run_with_deadline

        def grab_tree():
            with thread_runtime() as rt:
                return rt.root().children()

        kids = run_with_deadline(grab_tree, 1.0, what='取整树')
    """
    import threading

    box: dict = {}
    done = threading.Event()

    def target():
        try:
            box['value'] = call()
        except BaseException as exc:          # noqa: BLE001 - 原样带回调用方线程
            box['error'] = exc
        finally:
            done.set()

    worker = threading.Thread(target=target, name='spycore-deadline', daemon=True)
    budget = max(0.0, float(timeout))
    start = clock()
    worker.start()
    if not done.wait(budget):
        error = UiaTimeout(f'{what}超过硬截止：{budget:g}s 内没返回，'
                           f'已放后台继续跑（不可取消）', op='deadline')
        error.elapsed = clock() - start
        error.budget = budget
        error.hard = True
        raise error
    if 'error' in box:
        raise box['error']
    return box.get('value')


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


def find_first(parent, timeout: float = 5.0, interval: float = 0.05, *,
               depth: 'int | None' = None, scope=None,
               clock=time.monotonic, sleep=time.sleep, **conditions):
    """在 ``parent`` 下轮询查找第一个命中项；等不到抛 :class:`UiaTimeout`。

    这就是老包 ``control.Exists(maxSearchSeconds, searchIntervalSeconds)`` 的等价物，
    只是**命中就返回元素本身**，而不是让你再回头按同一串条件调一次
    :meth:`Element.find_first`（那第二次找的是「现在的界面」，中间状态可能已经变了）。

        edit = wait.find_first(dlg, 3.0, automation_id='EDT')
        wait.find_first(dlg, 1.0, name='就绪', depth=1)     # 只在直接子级里找

    ``conditions`` 原样转给 :meth:`Element.find_first`（``name`` /
    ``class_name`` / ``automation_id`` / ``control_type`` 四项精确条件），
    ``depth`` / ``scope`` 显式给才转发 —— 保持 ``find_first`` 的默认语义不被这里改写。

    ``interval=0`` 是紧凑轮询（默认 0.05 s）：一次 ``FindFirst`` 起步 1 ms 级，
    但目标进程忙时会到几十毫秒，所以别把 interval 压到 0 去等一个慢 provider，
    会把一个核打满。
    """
    kwargs = dict(conditions)
    if depth is not None:
        kwargs['depth'] = depth
    if scope is not None:
        kwargs['scope'] = scope
    return wait_until(lambda: parent.find_first(**kwargs), timeout, interval,
                      clock=clock, sleep=sleep,
                      what='控件出现' + _describe(kwargs))


def window(title: str, timeout: float = 5.0, interval: float = 0.2, *,
           clock=time.monotonic, sleep=time.sleep):
    """等某个标题的顶层窗口出现；等到返回 :class:`Element`，等不到抛 :class:`UiaTimeout`。

    给「点了按钮，新窗口正在弹」这种场景用 —— 不要 ``sleep(1)`` 猜。底层是
    :func:`spycore.uiapp.quick.window`；标题按**完全相等**匹配（与 ``quick.window``
    同一口径，不做前缀/正则），要模糊匹配请在 :func:`wait_until` 里自己列窗口按 ``in`` 判断。

    **代价不对称，别把 interval 设得很小**（0.2.22 实测）：``FindWindowW`` 找得到句柄时
    一次 1~2 ms；**找不到时**要退去枚举整个桌面顶层窗口，本机同一函数实测 85 ms ~ 1.7 s
    （随桌面窗口数与机器负载起伏，跨运行差 20×）。窗口真会弹的场景，第一次探到就返回，
    代价只有那一次毫秒级命中；窗口根本不会弹的场景，一次 ``timeout=5 / interval=0.05``
    会白跑几十次全桌面枚举。所以要等就按「它大概多久会出来」给 ``timeout``，
    ``interval`` 默认就是 ``0.2``，别往小里调。

    **``timeout`` 只控制「要不要再探一次」，不中断已经发出去的查找**：一次
    ``FindFirst(Descendants)`` 本身可能跑好几秒（provider 慢、跨进程），预算 0.8 s
    实测等出 6.0 s 是正常的 —— 那 6 s 花在**单次调用内部**，不是我们多轮询了。
    要「硬截止」只能在外面套线程/超时，本层不假装能做到。

        dlg = wait.window('另存为', 3.0)        # interval 默认 0.2
        dlg = wait.window('另存为', 3.0, 0.5)    # 桌面窗口特别多时可以更懒
    """
    from . import quick
    return wait_until(lambda: quick.window(title), timeout, interval,
                      clock=clock, sleep=sleep, what=f'窗口出现（标题 {title!r}）')


def _describe(kwargs: dict) -> str:
    """把查找条件压成一句短话，只用于超时消息。"""
    if not kwargs:
        return ''
    parts = []
    for key in ('name', 'automation_id', 'class_name', 'control_type', 'depth'):
        if key in kwargs:
            parts.append(f'{key}={kwargs[key]!r}')
    if not parts:
        parts = [f'{len(kwargs)} 项条件']
    return '（' + ', '.join(parts) + '）'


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

