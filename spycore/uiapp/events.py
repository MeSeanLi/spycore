"""UIA 事件订阅：不轮询地等事件发生。

为什么要有这一层
----------------
老包 ``uiautomation 2.0.29`` 全量源码里 ``EventHandler`` 出现 0 次 —— 它只能
``while not cond: sleep``。轮询的代价是两头都差：间隔小了烧 CPU，间隔大了白白
多等一个间隔；而且「点了没反应」和「点了但慢」分不开。

这里给一条常驻的**事件线程**：自己建 STA 套间、自己泵消息、把 provider 投上来的
事件压成纯数据后放进队列。调用方在任意线程 ``get()`` 即可。

三条必须知道的限制（都是实测，不是理论）
------------------------------------
1. **必须有消息泵**。UIA 把事件当窗口消息投到订阅线程的队列上，光挂 handler
   不泵消息，一条也收不到（:func:`_nopump_sink` 就是那个反面教材）。
2. **上报什么由 provider 决定**。WinForms 走的是 MSAA 桥，实测只稳定上报
   ``FocusChanged``；``Invoke`` 事件一条都不来（服务端根本没这个通知），属性/
   结构事件也不来。所以「等点击生效」不能只靠事件，:func:`wait_for` 支持
   ``fallback`` 轮询判据，两者可以并用。
3. **事件线程只做搬运**：把 sender 读成纯数据、入队。不要在 handler 里做动作
   （在事件线程里点控件 = 在一个正在分发的事件里再发事件）。

线程规则
--------
``Event.element()`` 返回的 ``Element`` 绑在事件线程上，**只在 ``callback`` 内部
有效**；出了 callback 请用 :attr:`Event.sender` 这份纯数据。
"""

from __future__ import annotations

import ctypes
import queue
import threading
import time
from ctypes import wintypes

import comtypes
from comtypes import COMObject

from .element import Element
from .errors import UiaError
from .runtime import drop_thread_runtime, thread_runtime
from .screen import pin_thread_dpi_awareness, restore_thread_dpi_awareness

user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

QS_ALLINPUT = 0x04FF
PM_REMOVE = 0x0001

user32.MsgWaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.c_void_p,
                                             wintypes.BOOL, wintypes.DWORD, wintypes.DWORD]
user32.MsgWaitForMultipleObjects.restype = wintypes.DWORD
user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                                wintypes.UINT, wintypes.UINT]
user32.PeekMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.SetEvent.restype = wintypes.BOOL

#: 事件名 → id。值与 ``UIAutomationClient`` 头文件一致（用 comtypes 生成的常量对过）。
#: 只列常用的，其余直接用整数 id。
EVENT_IDS = {
    'ToolTipOpened': 20000,
    'ToolTipClosed': 20001,
    'StructureChanged': 20002,
    'MenuOpened': 20003,
    'AutomationPropertyChanged': 20004,
    'FocusChanged': 20005,
    'AsyncContentLoaded': 20006,
    'MenuClosed': 20007,
    'LayoutInvalidated': 20008,
    'Invoke': 20009,
    'SelectionItemAddedToSelection': 20010,
    'SelectionItemRemovedFromSelection': 20011,
    'SelectionItemSelected': 20012,
    'SelectionInvalidated': 20013,
    'TextSelectionChanged': 20014,
    'TextChanged': 20015,
    'WindowOpened': 20016,
    'WindowClosed': 20017,
    'MenuModeStart': 20018,
    'MenuModeEnd': 20019,
    'InputReachedTarget': 20020,
    'InputReachedOtherElement': 20021,
    'InputDiscarded': 20022,
    'SystemAlert': 20023,
    'LiveRegionChanged': 20024,
    'Notification': 20035,
    'DragStart': 20026,
    'DragCancel': 20027,
    'DragComplete': 20028,
    'DropTargetDragEnter': 20029,
    'DropTargetDragLeave': 20030,
    'Dropped': 20031,
}

#: 反查用（同一 id 可能有多个名字，取第一个）。
EVENT_NAMES = {value: key for key, value in reversed(list(EVENT_IDS.items()))}

#: 别名：不同人叫法不同，这些是文档里常见的写法。
ALIASES = {
    'focus': 'FocusChanged',
    'focuschanged': 'FocusChanged',
    'invoked': 'Invoke',
    'invoke_invoked': 'Invoke',
    'invokeinvoked': 'Invoke',
    'click': 'Invoke',
    'structure': 'StructureChanged',
    'structurechanged': 'StructureChanged',
    'property': 'AutomationPropertyChanged',
    'propertychanged': 'AutomationPropertyChanged',
    'value': 'AutomationPropertyChanged',
    'text': 'TextChanged',
    'window': 'WindowOpened',
    'windowopened': 'WindowOpened',
    'windowclosed': 'WindowClosed',
}

#: 三个特殊事件不走 ``AddAutomationEventHandler``，各有专用入口。
KIND_FOCUS = 'focus'
KIND_STRUCTURE = 'structure'
KIND_PROPERTY = 'property'
KIND_AUTOMATION = 'automation'

_SPECIAL_KIND = {
    'FocusChanged': KIND_FOCUS,
    'StructureChanged': KIND_STRUCTURE,
    'AutomationPropertyChanged': KIND_PROPERTY,
}

#: TreeScope 名字 → 值。
SCOPES = {'element': 1, 'children': 2, 'descendants': 4, 'subtree': 7}

#: 结构变化的类型（``StructureChangeType``）。
STRUCTURE_CHANGES = {
    0: 'ChildAdded',
    1: 'ChildRemoved',
    2: 'ChildrenReordered',
    3: 'ChildrenInvalidated',
    4: 'SubtreeCreated',
}

_MAX_ERRORS = 20


def event_id_of(event) -> int:
    """名字 / 别名 / 整数 → 事件 id。认不出来抛 ``UiaError`` 并列出可用名。"""
    if isinstance(event, int):
        return int(event)
    key = str(event).strip()
    if not key:
        raise UiaError('事件名不能为空', op='events')
    if key in EVENT_IDS:
        return EVENT_IDS[key]
    lowered = key.lower().replace('_', '').replace('-', '').replace(' ', '')
    for alias, name in ALIASES.items():
        if alias == lowered:
            return EVENT_IDS[name]
    for name, value in EVENT_IDS.items():
        if name.lower() == lowered:
            return value
    known = '、'.join(sorted(EVENT_IDS))
    raise UiaError(f'未知事件名 {key!r}（可用：{known}；或直接给整数 id）', op='events')


def event_name_of(event) -> str:
    """id → 名字；没登记过的 id 回 ``f'Event{id}'``。"""
    value = event_id_of(event)
    return EVENT_NAMES.get(value, f'Event{value}')


class Event:
    """一条事件：纯数据 + 一个只在回调内有效的元素。

    ``sender`` 是 dict：``name`` / ``control_type`` / ``automation_id`` /
    ``class_name`` / ``runtime_id`` / ``process_id`` / ``native_window_handle``。
    哪一项读不到就是 ``None``（provider 会在事件里给一个**只能读缓存**的元素，
    这时读属性会抛错，这里直接记 ``None``，不会让整条事件丢掉）。
    """

    __slots__ = ('event_id', 'name', 'sender', 'data', 'when', '_element')

    def __init__(self, event_id: int, name: str, sender: dict, data=None,
                 when: float | None = None, element: Element | None = None) -> None:
        self.event_id = int(event_id)
        self.name = name
        self.sender = sender
        self.data = data
        self.when = time.monotonic() if when is None else when
        self._element = element

    def element(self) -> Element | None:
        """发事件的元素（**只在 ``callback`` 里有效**，出线程即作废）。"""
        return self._element

    def __repr__(self) -> str:
        who = self.sender.get('name') or self.sender.get('automation_id') or ''
        extra = ''
        if self.data is not None:
            extra = f' data={self.data!r}'
        return f'Event({self.name}!{self.event_id} {who!r}{extra})'


class Subscription:
    """一条订阅：``get()`` 拿事件，``close()`` 退订。可当上下文管理器用。"""

    __slots__ = ('_bus', '_kind', '_event_id', '_name', '_queue', '_callback',
                 '_maxsize', '_closed', '_dropped', '_errors', '_stats',
                 '_raw_target', '_handler', '_scope', '_properties')

    def __init__(self, event_id: int, name: str, *, callback=None, maxsize: int = 0,
                 bus=None, kind: str = KIND_AUTOMATION) -> None:
        self._bus = bus
        self._kind = kind
        self._event_id = int(event_id)
        self._name = name
        self._maxsize = int(maxsize)
        self._queue: queue.Queue = queue.Queue(maxsize=self._maxsize)
        self._callback = callback
        self._closed = False
        self._dropped = 0
        self._errors: list[str] = []
        self._stats = {'received': 0}
        self._raw_target = None
        self._handler = None
        self._scope = None
        self._properties = None

    # ------------------------------------------------------------------ 读
    @property
    def event_id(self) -> int:
        return self._event_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def received(self) -> int:
        """累计收到多少条（含已取走的）。"""
        return self._stats['received']

    @property
    def dropped(self) -> int:
        """``maxsize`` 满时丢掉的条数。默认队列无界，恒为 0。"""
        return self._dropped

    @property
    def errors(self) -> list[str]:
        """handler 里抛过的异常（最多留 20 条）。"""
        return list(self._errors)

    def get(self, timeout: float | None = None, *, default=None):
        """取一条事件；超时回 ``default``（默认 ``None``）。

        超时不是异常：事件本来就可能没发生（用户没点、provider 不上报）。
        要「必须拿到，否则报错」用 :func:`wait_for(required=True)`。
        """
        if timeout is not None and timeout < 0:
            raise ValueError(f'timeout 不能为负：{timeout!r}')
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return default

    def drain(self) -> list:
        """把当前积压的事件全部取出来（不等待）。"""
        items = []
        while True:
            try:
                items.append(self._queue.get_nowait())
            except queue.Empty:
                return items

    # ------------------------------------------------------------------ 收
    def _deliver(self, event: Event) -> None:
        """handler 内部调用：入队 + 回调。任何异常都不许冒回 COM。"""
        self._stats['received'] += 1
        if self._maxsize:
            try:
                self._queue.put_nowait(event)
            except queue.Full:
                try:
                    self._queue.get_nowait()
                    self._dropped += 1
                except queue.Empty:
                    pass
                try:
                    self._queue.put_nowait(event)
                except queue.Full:
                    self._dropped += 1
        else:
            self._queue.put(event)
        callback = self._callback
        if callback is not None:
            try:
                callback(event)
            except BaseException as exc:          # noqa: BLE001 - 用户回调出错不影响泵
                self._note_error(exc)

    def _note_error(self, exc: BaseException) -> None:
        if len(self._errors) < _MAX_ERRORS:
            self._errors.append(f'{type(exc).__name__}: {exc}')

    # ------------------------------------------------------------------ 关
    def close(self, timeout: float = 5.0) -> bool:
        """退订。返回是否成功（已经关过也算成功）。"""
        if self._closed:
            return True
        self._closed = True
        bus = self._bus
        if bus is None:
            return True
        return bool(bus._unlisten(self, timeout=timeout))

    def __enter__(self) -> 'Subscription':
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def __repr__(self) -> str:
        state = 'closed' if self._closed else f'queued={self._queue.qsize()}'
        return f'Subscription({self._name}!{self._event_id}, {state})'


# ---------------------------------------------------------------------- 事件线程


def _handler_class(kind: str, uia_mod):
    """按事件类型生成 comtypes 的 COM 回调类（同类共用一个类）。"""
    cache = getattr(uia_mod, '_spycore_handler_cache', None)
    if cache is None:
        cache = {}
        try:
            uia_mod._spycore_handler_cache = cache
        except Exception:                          # noqa: BLE001 - 挂不上就每次新建
            cache = {}
    key = kind
    if key in cache:
        return cache[key]

    if kind == KIND_FOCUS:
        class FocusHandler(COMObject):
            _com_interfaces_ = [uia_mod.IUIAutomationFocusChangedEventHandler]

            def HandleFocusChangedEvent(self, sender):
                sub = self._spycore_sub
                if sub is None or sub._closed:
                    return
                try:
                    sub._deliver(_build_event(sub, self._spycore_runtime, None, sender))
                except BaseException as exc:            # noqa: BLE001
                    sub._note_error(exc)

        cls = FocusHandler
    elif kind == KIND_STRUCTURE:
        class StructureHandler(COMObject):
            _com_interfaces_ = [uia_mod.IUIAutomationStructureChangedEventHandler]

            def HandleStructureChangedEvent(self, sender, changeType, runtimeId):
                sub = self._spycore_sub
                if sub is None or sub._closed:
                    return
                try:
                    data = {'change': int(changeType),
                            'change_name': STRUCTURE_CHANGES.get(int(changeType), '?')}
                    sub._deliver(_build_event(sub, self._spycore_runtime, None, sender, data))
                except BaseException as exc:            # noqa: BLE001
                    sub._note_error(exc)

        cls = StructureHandler
    elif kind == KIND_PROPERTY:
        class PropertyHandler(COMObject):
            _com_interfaces_ = [uia_mod.IUIAutomationPropertyChangedEventHandler]

            def HandlePropertyChangedEvent(self, sender, propertyId, newValue):
                sub = self._spycore_sub
                if sub is None or sub._closed:
                    return
                try:
                    data = {'property_id': int(propertyId),
                            'value': _variant_value(newValue)}
                    sub._deliver(_build_event(sub, self._spycore_runtime, None, sender, data))
                except BaseException as exc:            # noqa: BLE001
                    sub._note_error(exc)

        cls = PropertyHandler
    else:
        class AutomationHandler(COMObject):
            _com_interfaces_ = [uia_mod.IUIAutomationEventHandler]

            def HandleAutomationEvent(self, sender, eventId):
                sub = self._spycore_sub
                if sub is None or sub._closed:
                    return
                try:
                    sub._deliver(_build_event(sub, self._spycore_runtime, int(eventId), sender))
                except BaseException as exc:            # noqa: BLE001
                    sub._note_error(exc)

        cls = AutomationHandler

    cache[key] = cls
    return cls


def _variant_value(value):
    """``VARIANT`` → 普通 Python 值；认不出的类型原样给 ``repr``。"""
    if value is None:
        return None
    for attr in ('value',):
        try:
            return getattr(value, attr)
        except Exception:                          # noqa: BLE001
            pass
    return repr(value)


def _safe(getter, default=None):
    try:
        return getter()
    except Exception:                              # noqa: BLE001 - 事件里的元素常常只读缓存
        return default


def _build_event(sub: 'Subscription', runtime, event_id, sender, data=None) -> Event:
    """把 COM 的 sender 压成纯数据。读属性失败的项目记 ``None``。"""
    element = None
    snapshot = {'name': None, 'control_type': None, 'automation_id': None,
                'class_name': None, 'runtime_id': None, 'process_id': None,
                'native_window_handle': None}
    if sender is not None:
        try:
            element = Element(runtime, sender)
        except Exception:                          # noqa: BLE001
            element = None
        if element is not None:
            snapshot['name'] = _safe(lambda: element.name)
            snapshot['control_type'] = _safe(lambda: element.control_type)
            snapshot['automation_id'] = _safe(lambda: element.automation_id)
            snapshot['class_name'] = _safe(lambda: element.class_name)
            snapshot['runtime_id'] = _safe(lambda: element.runtime_id)
            snapshot['process_id'] = _safe(lambda: element.process_id)
            snapshot['native_window_handle'] = _safe(lambda: element.native_window_handle)
    if event_id is None:
        event_id = sub._event_id
    return Event(event_id, event_name_of(event_id), snapshot, data, element=element)


class PendingSubscription:
    """一次**还没注册完**的订阅。由 :meth:`EventBus.listen_nowait` 立刻返回。

    存在的理由：注册要现造 comtypes 事件接口、还要往 provider 上挂 handler，机器忙时
    实测到过 **240 s**（0.2.33 同机实测）。``listen`` 是同步的，这 240 s 会把调用线程
    一起冻住；``listen_nowait`` 只把活排给事件线程就返回，调用方可以先干别的，
    要用的时候再 ``wait()``：

    >>> pending = bus.listen_nowait('FocusChanged')      # doctest: +SKIP
    >>> do_something_else()                              # 这期间注册在后台进行
    >>> sub = pending.wait(timeout=300)                  # 真要用再等

    ``wait()`` 拿到的是同一个 :class:`Subscription`，之后用法完全一样。
    注册失败会原样抛（消息里带「注册 N 秒未返回」的归因），不会静默吞掉。
    """

    def __init__(self, bus: 'EventBus', sub: Subscription, future,
                 timeout_hint: float) -> None:
        self._bus = bus
        self._sub = sub
        self._future = future
        self._timeout_hint = timeout_hint
        self._ready = False
        self._error: BaseException | None = None
        self._cancel_requested = False

    # ------------------------------------------------------------------ 状态
    @property
    def done(self) -> bool:
        """注册是否已经有结论（成功或失败）。"""
        return self._ready or self._error is not None or self._future.done()

    @property
    def subscription(self) -> Subscription | None:
        """注册完成后拿到订阅；还没完成时回 ``None``（不抛）。"""
        return self._sub if self._ready else None

    # ------------------------------------------------------------------ 等待
    def wait(self, timeout: float | None = None) -> Subscription:
        """等注册完成并返回 :class:`Subscription`。

        ``timeout`` 为 ``None`` 时用建总线时的 ``ready_timeout``（默认 30 s）。
        超时抛 :class:`UiaError`，原始异常原样抛。
        """
        if self._ready:
            return self._sub
        if self._error is not None:
            raise self._error
        limit = self._timeout_hint if timeout is None else timeout
        try:
            raw_target, scope_used = self._future.result(limit)
        except TimeoutError as exc:
            self._sub._closed = True
            err = UiaError(
                f'事件注册 {limit:g}s 未返回（listen_nowait 的等待上限）。机器忙时注册会很久'
                f'（0.2.33 真机实测到 240 s），调大 wait(timeout=) 或改用'
                f' listen(timeout=) 同步等；注册本身还在事件线程上继续，'
                f'想放弃就 cancel()',
                op='events')
            self._error = err
            raise err from exc
        except BaseException as exc:               # noqa: BLE001 - 原样转交
            self._sub._closed = True
            self._error = exc
            raise
        self._sub._raw_target = raw_target
        self._sub._scope = scope_used
        self._ready = True
        if self._cancel_requested:
            # 注册和 cancel 都排在事件线程的同一条队列上，FIFO 保证这条一定能注销掉
            self._bus._unlisten(self._sub)
        return self._sub

    def cancel(self, timeout: float | None = None) -> bool:
        """放弃这次订阅：注册还没跑完也能取消（注销排在同一队列后面，FIFO 保证顺序）。"""
        self._cancel_requested = True
        self._sub._closed = True
        if self._ready:
            return self._bus._unlisten(self._sub, timeout=5.0 if timeout is None else timeout)
        return True

    def __enter__(self) -> Subscription:
        return self.wait()

    def __exit__(self, *exc_info) -> None:
        self.cancel()

    def __repr__(self) -> str:
        state = 'ready' if self._ready else ('error' if self._error else 'pending')
        return f'PendingSubscription({self._sub.name!r}, {state})'


class EventBus:
    """一条事件线程 + 若干订阅。默认懒启动，``close()`` 收摊。

    >>> with EventBus() as bus:                       # doctest: +SKIP
    ...     with bus.listen('FocusChanged') as sub:
    ...         event = sub.get(timeout=3)
    """

    def __init__(self, name: str = 'spycore-events', *, ready_timeout: float = 30.0) -> None:
        self._name = name
        self._ready = threading.Event()
        self._stopping = threading.Event()
        self._ops: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._error: BaseException | None = None
        self._wake = kernel32.CreateEventW(None, False, False, None)   # 自动复位
        self._thread = threading.Thread(target=self._loop, name=name, daemon=True)
        self._thread.start()
        if not self._ready.wait(ready_timeout):
            raise UiaError(f'事件线程在 {ready_timeout}s 内没起来', op='events')

    # ------------------------------------------------------------------ 线程体
    def _loop(self) -> None:
        dpi_token = pin_thread_dpi_awareness()
        comtypes.CoInitialize()                    # STA：UIA 事件要求
        runtime = thread_runtime()
        uia = runtime.uia                          # 触发绑定（首次会生成类型库）
        msg = wintypes.MSG()
        wake = ctypes.c_void_p(self._wake)
        try:
            self._ready.set()
            while True:
                self._run_ops()
                if self._stopping.is_set():
                    return
                # 等消息：事件本身就是投到这个队列上的窗口消息，不等就一定收不到。
                user32.MsgWaitForMultipleObjects(1, wake, False, 100, QS_ALLINPUT)
                self._pump(msg)
        except BaseException as exc:               # noqa: BLE001 - 记录后退出
            self._error = exc
            self._ready.set()
        finally:
            self._run_ops()
            try:
                uia.RemoveAllEventHandlers()
            except Exception:                      # noqa: BLE001
                pass
            drop_thread_runtime()
            comtypes.CoUninitialize()
            restore_thread_dpi_awareness(dpi_token)

    def _pump(self, msg) -> None:
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _run_ops(self) -> None:
        while True:
            try:
                fn, future = self._ops.get_nowait()
            except queue.Empty:
                return
            if future is None:
                try:
                    fn()
                except Exception:                  # noqa: BLE001 - 收摊阶段的清理
                    pass
                continue
            try:
                future.set_result(fn())
            except BaseException as exc:           # noqa: BLE001 - 原样转交调用方
                future.set_exception(exc)

    def _submit(self, fn, timeout: float = 30.0):
        from concurrent.futures import Future
        future: Future = Future()
        self._ops.put((fn, future))
        if self._wake:
            kernel32.SetEvent(self._wake)
        return future.result(timeout)

    def _dispatch(self, fn):
        """把活排给事件线程，**不等**结果，只回一个 future。"""
        from concurrent.futures import Future
        future: Future = Future()
        self._ops.put((fn, future))
        if self._wake:
            kernel32.SetEvent(self._wake)
        return future

    # ------------------------------------------------------------------ 订阅
    @property
    def alive(self) -> bool:
        return self._thread.is_alive() and self._error is None

    @property
    def error(self) -> BaseException | None:
        """事件线程自己抛出的异常（如果有）。"""
        return self._error

    def listen(self, event='FocusChanged', target=None, *, scope=None, callback=None,
               properties=None, maxsize: int = 0, timeout: float = 120.0) -> Subscription:
        """订阅一个事件，返回 :class:`Subscription`。

        ``event`` 名字（``'FocusChanged'`` / ``'Invoke'`` / …）、别名或整数 id。
        ``target`` 为 ``None`` 表示整个桌面；给 ``Element`` 或 HWND 表示只盯它
        （``scope`` 默认: 定位到具体控件时 ``'element'``，只给窗口时 ``'subtree'``）。
        ``properties`` 只在属性事件上用（``'AutomationPropertyChanged'``），元素名
        或整数 id 的序列；给 ``None`` 表示「所有属性」，实测会明显更吵。

        ``timeout`` 是**注册**等待上限（在事件线程上建 handler），不是等事件的
        时长。默认 30 s：正常注册 6~12 ms，但进程里第一次注册要现场生成 comtypes
        类型库、机器被别的重活抢满时会到秒级（真机冒烟见过 >10 s），原来 10 s
        的默认值会把这种冷启动误报成「事件线程挂了」。

        不想让注册冻住调用线程就用 :meth:`listen_nowait`（0.2.34 新增）。
        """
        sub, spec, kind, scope_value = self._prepare(
            event, target, scope=scope, callback=callback,
            properties=properties, maxsize=maxsize)

        def register():
            return _register(self, sub, spec, kind, scope_value)

        try:
            raw_target, scope_used = self._submit(register, timeout=timeout)
        except TimeoutError as exc:
            sub._closed = True
            raise UiaError(
                f'事件注册 {timeout:g}s 未返回。本进程第一次注册要现造 comtypes 事件接口，'
                f'机器忙时更久（0.2.32 实测 0.3~49 s，第二次也可能几秒；类型库已随包带，'
                f'0.2.31 之前那种 76 s 的现场生成没有了）。调大 timeout=，'
                f'或用 events.prewarm() 把它记到启动账上',
                op='events') from exc
        except BaseException:
            sub._closed = True
            raise
        sub._raw_target = raw_target
        sub._scope = scope_used
        return sub

    def listen_nowait(self, event='FocusChanged', target=None, *, scope=None, callback=None,
                      properties=None, maxsize: int = 0,
                      timeout: float | None = None) -> PendingSubscription:
        """订阅但**不等注册完成**，立刻返回 :class:`PendingSubscription`（0.2.34 新增）。

        参数与 :meth:`listen` 完全一样；区别只有一个：注册跑在事件线程上，调用线程
        不被冻住。机器忙时注册实测到过 240 s，那时同步 ``listen`` 会把你的线程一起
        挂住，这个不会。

        ``timeout`` 只是记在返回对象里、给 ``wait()`` 当默认上限用，**本方法不会等**。
        """
        sub, spec, kind, scope_value = self._prepare(
            event, target, scope=scope, callback=callback,
            properties=properties, maxsize=maxsize)

        def register():
            return _register(self, sub, spec, kind, scope_value)

        future = self._dispatch(register)
        hint = 30.0 if timeout is None else timeout
        return PendingSubscription(self, sub, future, hint)

    def _prepare(self, event, target, *, scope, callback, properties, maxsize):
        if not self.alive:
            raise UiaError('事件线程已退出，不能再订阅', op='events')
        event_id = event_id_of(event)
        name = event_name_of(event_id)
        kind = _SPECIAL_KIND.get(name, KIND_AUTOMATION)
        if kind == KIND_FOCUS and target is not None:
            raise UiaError('FocusChanged 是全局事件（UIA 只有桌面级入口），target 必须为 None',
                           op='events')
        spec = _target_spec(target)
        scope_value = _scope_value(scope)
        sub = Subscription(event_id, name, callback=callback, maxsize=maxsize,
                           bus=self, kind=kind)
        sub._properties = _property_ids(properties) if kind == KIND_PROPERTY else None
        return sub, spec, kind, scope_value

    def _unlisten(self, sub: Subscription, *, timeout: float = 5.0) -> bool:
        def drop():
            _unregister(self, sub)
            sub._raw_target = None                 # 在事件线程上放掉 COM 引用
            sub._handler = None
            return True

        try:
            return bool(self._submit(drop, timeout=timeout))
        except BaseException as exc:               # noqa: BLE001
            sub._note_error(exc)
            return False

    # ------------------------------------------------------------------ 收摊
    def close(self, timeout: float = 3.0) -> bool:
        """停线程并退掉所有订阅。可重复调用。"""
        with self._lock:
            if self._stopping.is_set():
                return True
            self._stopping.set()
            if self._wake:
                kernel32.SetEvent(self._wake)
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def __enter__(self) -> 'EventBus':
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def __repr__(self) -> str:
        return f'EventBus({self._name!r}, alive={self.alive})'


# ---------------------------------------------------------------------- 内部工具


def _scope_value(scope):
    if scope is None:
        return None
    if isinstance(scope, int):
        return scope
    key = str(scope).strip().lower()
    if key in SCOPES:
        return SCOPES[key]
    raise UiaError(f'未知 scope {scope!r}（可用：{"/".join(SCOPES)}）', op='events')


def _property_ids(properties):
    if properties is None:
        return None
    from .props import PROPERTY_IDS
    ids = []
    for item in properties:
        if isinstance(item, int):
            ids.append(int(item))
        else:
            key = str(item)
            if key not in PROPERTY_IDS:
                known = '、'.join(sorted(PROPERTY_IDS))
                raise UiaError(f'未知属性名 {key!r}（可用：{known}）', op='events')
            ids.append(PROPERTY_IDS[key])
    return ids or None


def _target_spec(target):
    """把调用方的 target 压成**跨线程安全**的描述（只有 int 与字符串）。

    ``Element`` 不能跨线程传（COM 指针绑套间），但它身上的 hwnd / 名字 / 自动化 id
    都是纯数据，拿这几个在事件线程上重新解析一次即可。
    """
    if target is None:
        return None
    if isinstance(target, int):
        return {'hwnd': int(target), 'automation_id': '', 'name': '', 'control_type': None}
    hwnd = getattr(target, 'native_window_handle', None)
    if not hwnd:
        raise UiaError('target 只能是 Element、HWND 或 None（拿不到窗口句柄）', op='events')
    return {
        'hwnd': int(hwnd),
        'automation_id': _safe(lambda: target.automation_id, '') or '',
        'name': _safe(lambda: target.name, '') or '',
        'control_type': _safe(lambda: target.control_type),
    }


def _resolve(spec, runtime):
    """在事件线程上把 spec 解析成 ``(raw element, scope)``。"""
    from . import quick                          # 局部导入：避免包内循环
    if spec is None:
        element = quick.root_element()
        return element.raw, SCOPES['subtree'], element
    window = quick.element_from_handle(spec['hwnd'])
    if window is None:
        raise UiaError(f"找不到 hwnd={spec['hwnd']} 对应的窗口", op='events')
    aid = spec.get('automation_id') or ''
    name = spec.get('name') or ''
    control_type = spec.get('control_type')
    if aid or name:
        kwargs = {}
        if aid:
            kwargs['automation_id'] = aid
        if name:
            kwargs['name'] = name
        if control_type:
            kwargs['control_type'] = control_type
        found = _safe(lambda: window.find_first(**kwargs))
        if found is not None:
            return found.raw, SCOPES['element'], found
    return window.raw, SCOPES['subtree'], window


def _register(bus: EventBus, sub: Subscription, spec, kind: str, scope_value):
    """（事件线程内）挂 handler，返回 ``(raw_target, scope)``。"""
    import comtypes.gen.UIAutomationClient as uia_mod
    runtime = thread_runtime()
    uia = runtime.uia
    raw_target, scope, element = _resolve(spec, runtime)
    if scope_value is not None and spec is not None:
        scope = scope_value
    handler = _handler_class(kind, uia_mod)()
    handler._spycore_sub = sub
    handler._spycore_runtime = runtime

    if kind == KIND_FOCUS:
        uia.AddFocusChangedEventHandler(None, handler)
    elif kind == KIND_STRUCTURE:
        uia.AddStructureChangedEventHandler(raw_target, scope, None, handler)
    elif kind == KIND_PROPERTY:
        uia.AddPropertyChangedEventHandler(raw_target, scope, None, handler,
                                           _property_array(sub._properties))
    else:
        uia.AddAutomationEventHandler(sub._event_id, raw_target, scope, None, handler)
    sub._handler = handler
    return raw_target, scope


def _unregister(bus: EventBus, sub: Subscription) -> None:
    """（事件线程内）按类型撤掉 handler。"""
    handler = sub._handler
    if handler is None:
        return
    runtime = thread_runtime()
    uia = runtime.uia
    kind = sub._kind
    try:
        if kind == KIND_FOCUS:
            uia.RemoveFocusChangedEventHandler(handler)
        elif kind == KIND_STRUCTURE:
            uia.RemoveStructureChangedEventHandler(handler)
        elif kind == KIND_PROPERTY:
            uia.RemovePropertyChangedEventHandler(sub._raw_target, handler)
        else:
            uia.RemoveAutomationEventHandler(sub._event_id, sub._raw_target, handler)
    except Exception:                          # noqa: BLE001 - 窗口没了也算退订成功
        pass


def _property_array(ids):
    """``PROPERTYID`` 序列 → ``SAFEARRAY`` 指针（``AddPropertyChangedEventHandler`` 要）。

    ``None`` 表示「不过滤」，UIA 用 ``NULL`` 表示，但那时会对每个属性都发事件，
    实测噪音很大；调用方要全量就显式传 ``[]``？不 —— 这里统一要求给名单，
    免得默认把事件队列打爆。
    """
    from comtypes.automation import _midlSAFEARRAY
    if not ids:
        raise UiaError('属性事件必须给 properties（元素名或属性 id 序列）', op='events')
    return _midlSAFEARRAY(ctypes.c_int).create([int(i) for i in ids])


# ---------------------------------------------------------------------- 便捷入口


_PREWARM: list[float] = []


def prewarm(timeout: float = 120.0) -> float:
    """把本进程「第一次注册事件」的固定开销提前付掉，并把这笔账单独记下来。

    **它不承诺「预热之后 listen 就是毫秒级」**（0.2.31 的 docstring 这么写过，
    被 WorkBuddy 独立测试的 D05 打了回来，0.2.32 按实测改正）：

    ======================  ==========================================
    口径                    实测（0.2.32，同一台机器反复跑）
    ======================  ==========================================
    首次 listen / prewarm    **0.3 s ~ 49 s**，多数在 0.3~3.5 s
    同进程第二次 listen      0.1~1.2 s
    先 prewarm 再 listen    方向不稳定：有时 4.7 s → 0.3 s，有时 0.8 s → 2.8 s
    ======================  ==========================================

    结论按最保守的说法：这笔一次性开销**主要由机器负载决定**，prewarm 只能把其中
    **一部分**搬到启动时，剩下那部分跟着每次建总线/建 handler 走，预热省不掉；
    两次跑出来的方向还会相反。所以别把 prewarm 当加速手段 —— 它的用途只有一个：
    启动时把这段耗时**记到账上**，不让它混进「等事件」的里程碑里。

    0.2.31 之前见过的 76 s 首次注册，主因是 comtypes 现场生成 UIA 类型库；
    0.2.32 起类型库随包带（见 :mod:`.typelib`），那条路已经堵上，但「机器忙就慢」
    堵不掉 —— 长任务请自己放大 ``timeout=``。

    返回本次或上次付出的毫秒数；已经预热过就直接回上次的值。做不成就原样往外抛。
    """
    if _PREWARM:
        return _PREWARM[0]
    started = time.perf_counter()
    bus = EventBus(ready_timeout=timeout)
    try:
        sub = bus.listen('focus', None, maxsize=1, timeout=timeout)
        sub.close()
    finally:
        bus.close()
    _PREWARM.append((time.perf_counter() - started) * 1000)
    return _PREWARM[0]


def wait_for(event, target=None, *, timeout: float = 5.0, scope=None, callback=None,
             properties=None, predicate=None, required: bool = False):
    """建一条临时事件总线，等一条事件，然后收摊。

    ``required=False``（默认）时超时回 ``None``；``True`` 时抛 ``UiaTimeout``。
    ``predicate(event)`` 为真才算命中，其余事件丢掉继续等 —— 用来过滤「随便哪个
    焦点变化」这类噪音。
    """
    from .errors import UiaTimeout
    started = time.monotonic()
    bus = EventBus()
    try:
        sub = bus.listen(event, target, scope=scope, callback=callback,
                         properties=properties)
        try:
            while True:
                left = timeout - (time.monotonic() - started)
                if left <= 0:
                    break
                item = sub.get(timeout=left)
                if item is None:
                    break
                if predicate is None or predicate(item):
                    return item
        finally:
            sub.close()
    finally:
        bus.close()
    if required:
        raise UiaTimeout(f'{event_name_of(event)} 在 {timeout}s 内没来',
                         op='events')
    return None


__all__ = [
    'ALIASES', 'EVENT_IDS', 'EVENT_NAMES', 'Event', 'EventBus', 'PendingSubscription',
    'SCOPES', 'STRUCTURE_CHANGES', 'Subscription', 'event_id_of', 'event_name_of',
    'prewarm', 'wait_for',
]
