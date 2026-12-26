"""会话：对外唯一的入口。

界面层只和这里打交道，拿到的永远是 ``Future`` 和纯数据（``Node`` / ``Metrics``）。
元素句柄用整数代替真实 COM 对象，句柄只在工作线程里解析——这样 UI 线程
不可能误用跨线程的 COM 指针，也不需要 try/finally 到处管引用计数。
"""

from __future__ import annotations

from concurrent.futures import Future
from contextlib import contextmanager

from spycore.uiapp.element import Element
from spycore.uiapp.errors import UiaError, classify
from spycore.uiapp.metrics import Metrics
from spycore.uiapp.screen import contains_point
from .walk import build_tree, node_from
from spycore.uiapp.worker import UiaWorker


@contextmanager
def _com_op(op: str):
    """把跨进程 CAS 调用抛出的 COMError 统一翻译成本层异常。"""
    try:
        yield
    except UiaError:
        raise
    except Exception as exc:                  # noqa: BLE001
        raise classify(exc, op=op) from exc


class UiaSession:
    """一个 UIA 会话 = 一条 COM 线程 + 一张句柄表。"""

    def __init__(self, name: str = 'uia-session') -> None:
        self._worker = UiaWorker(name)
        self._handles: dict[int, Element] = {}
        self._next_handle = 1

    # ---------------------------------------------------------------- 线程

    def submit(self, fn, *args, **kwargs) -> Future:
        return self._worker.submit(fn, *args, **kwargs)

    def call(self, fn, *args, timeout: float = 30.0, **kwargs):
        return self._worker.call(fn, *args, timeout=timeout, **kwargs)

    def close(self, timeout: float = 2.0) -> bool:
        self._handles.clear()
        return self._worker.close(timeout)

    @property
    def alive(self) -> bool:
        return self._worker.alive

    # ---------------------------------------------------------------- 句柄（仅工作线程）

    def _remember(self, element: Element) -> int:
        handle = self._next_handle
        self._next_handle += 1
        self._handles[handle] = element
        return handle

    def _element(self, handle: int) -> Element:
        element = self._handles.get(handle)
        if element is None:
            raise UiaError(f'句柄 {handle} 不存在或已释放', op='handle')
        return element

    def forget(self, handle: int) -> Future:
        """释放一个句柄。批量建树的中间句柄应当及时丢掉。"""
        return self._worker.submit(self._handles.pop, handle, None)

    # ---------------------------------------------------------------- 顶层查询

    def windows(self, *, cached: bool = True) -> Future:
        """桌面根下的直接子元素，通常就是顶层窗口。返回 ``[(handle, Node)]``。"""

        def job():
            root = Element(self._worker.runtime, self._worker.runtime.root(), cached=False)
            items = root.children(cached=cached)
            return [(self._remember(el), node_from(el, 0)) for el in items]

        return self._worker.submit(job)

    def element_from_hwnd(self, hwnd: int) -> Future:
        """按窗口句柄取元素。返回 ``(handle, Node)``。"""

        def job():
            rt = self._worker.runtime
            with _com_op('element_from_hwnd'):
                raw = rt.uia.ElementFromHandle(hwnd)
            element = Element(rt, raw, cached=False)
            return self._remember(element), node_from(element, 0)

        return self._worker.submit(job)

    def at_point(self, x: int, y: int) -> Future:
        """屏幕坐标处的元素。返回 ``(handle, Node)``，取不到时 ``None``。"""

        def job():
            if not contains_point(x, y):
                return None               # 屏幕外：UIA 会回主屏桌面，不能当命中
            element = element_at_point(self._worker.runtime, x, y)
            if element is None:
                return None
            return self._remember(element), node_from(element, 0)

        return self._worker.submit(job)

    def ancestors(self, handle: int, *, limit: int = 64) -> Future:
        """沿父链往上（不含自己、不含桌面根），返回 ``[(handle, Node)]``。

        每层一次跨进程调用，``limit`` 是硬上限：坏掉的 provider 可能让父链成环。
        """

        def job():
            return [(self._remember(el), node_from(el, 0)) for el in self._walk_up(handle, limit)]

        return self._worker.submit(job)

    def root_window(self, handle: int, *, limit: int = 64) -> Future:
        """所属顶层窗口的 HWND；找不到返回 0。

        判定口径：父链上**最后一个**带 HWND 的元素。中间壳层可能没有 HWND，
        不能一见 HWND 就停（早期老代码在这里把子级当成了顶层窗口）。
        """

        def job():
            hwnd = 0
            for el in self._walk_up(handle, limit):
                found = el.native_window_handle
                if found:
                    hwnd = found
            return hwnd

        return self._worker.submit(job)

    def _walk_up(self, handle: int, limit: int):
        """工作线程内用：从 ``handle`` 的父级一路往上，遇桌面根即停。"""
        desktop_rid = Element(self._worker.runtime, self._worker.runtime.root()).runtime_id
        cur = self._element(handle)
        out = []
        for _ in range(limit):
            parent = cur.parent()
            if parent is None:
                break
            if desktop_rid and parent.runtime_id == desktop_rid:
                break
            out.append(parent)
            cur = parent
        return out

    # ---------------------------------------------------------------- 树展开

    def children(self, handle: int, *, cached: bool = True) -> Future:
        """直接子元素，不递归。用于界面上的「展开一层」。"""

        def job():
            items = self._element(handle).children(cached=cached)
            return [(self._remember(el), node_from(el, 0)) for el in items]

        return self._worker.submit(job)

    def tree(self, handle: int, *, crash_watch: int = 0, **options) -> Future:
        """从 ``handle`` 展开子树。返回 ``(Node, truncated, Metrics)``。

        ``crash_watch`` 给个正整数（比如 50）就每 N 个节点探一次目标进程存活。
        对 EMC 这类「读到一半自己退出」的 .NET provider，这是唯一能定位崩在哪的办法：
        没有它，你只会看到一个三十秒的超时，连它是死是活都不知道。
        """

        def job():
            metrics = Metrics()
            element = self._element(handle)
            if crash_watch:
                from .guard import ProcessGuard

                options['on_node'] = ProcessGuard(element.process_id, every=crash_watch).check
            node, truncated = build_tree(element, metrics=metrics, **options)
            return node, truncated, metrics

        return self._worker.submit(job)

    def tree_at_point(self, x: int, y: int, **options) -> Future:
        """拾取器主路径：屏幕坐标 -> 整棵子树快照。"""

        def job():
            rt = self._worker.runtime
            metrics = Metrics()
            with metrics.span('pick'):
                if not contains_point(x, y):
                    return None
                element = element_at_point(rt, x, y)
            if element is None:
                return None
            node, truncated = build_tree(element, metrics=metrics, **options)
            return node, truncated, metrics

        return self._worker.submit(job)


def _point(x: int, y: int):
    """构造 UIA 要的 POINT。

    实测（``_team/_probe_point.py``）：只有 ctypes 的 ``wintypes.POINT`` 实例能过，
    裸元组会抛 ArgumentError，拆成两个 int 也不行。
    """
    from ctypes import wintypes

    point = wintypes.POINT()
    point.x = int(x)
    point.y = int(y)
    return point


def element_at_point(rt, x: int, y: int) -> Element | None:
    """「屏幕点 → 活 ``Element``」的**唯一实现**（同步、当前线程）。

    为什么住在这里：点解析原语（``IUIAutomation.ElementFromPoint``）在工程里
    只允许出现在两个地方 —— 老链漏斗 :mod:`spycore.live_access`（要带上原子
    细化与粒度对齐的策略）和新链本模块（策略无关的裸入口）。
    ``tests/test_atomic_policy.py`` 的 ``FunnelGuard`` 扫源码守这条线，
    任何第三个文件直接调这个原语都会被拦下。

    0.2.13 起三个调用点共用它：``Session.at_point``、``Session.tree_at_point``、
    以及库层 :func:`spycore.uiapp.quick.element_from_point`。以前后两个各自
    抄一份 ``try/except + Element()``，改一处会漏另外一处。

    失败一律 ``None``（provider 抛错、回空指针、坐标离谱都算「没问到」），
    不向上抛——调用方要区分「没命中」和「provider 坏了」请自己用
    ``find_all`` 或读 ``Element`` 属性。
    """
    try:
        raw = rt.uia.ElementFromPoint(_point(x, y))
    except Exception:                 # noqa: BLE001 - 见 docstring 最后一段
        return None
    if raw is None:
        return None
    return Element(rt, raw, cached=False)
