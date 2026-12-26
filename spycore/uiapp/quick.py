"""不需要常驻会话的一次性查询。

有些路径只想知道「桌面上现在有哪些顶层窗口」——复核失败时的归因、生成定位符
时数顶层序号。它们不该为了问一句就养一条常驻 COM 线程，也不该假设调用方线程
已经 ``CoInitialize``。这里给两个入口：一次性查询，和一段 COM 上下文。

线程规则：套间仍在当前线程上建，查完就放。所以**不要**在 UiaWorker 线程里调
这些函数（那里已经有 Runtime，直接用自己的）。真正的巡检、建树还是走
:class:`spycore.uiapp.UiaSession`。
"""

from __future__ import annotations

import contextlib
import threading

import comtypes

from .element import Element
from .runtime import drop_thread_runtime, thread_runtime

# 本线程套间嵌套层数。``com_apartment()`` 可嵌套，但**只有最外层退出**才放掉本
# 线程 Runtime —— 内层（``find_top_window`` / ``root_children`` / ``top_level``
# 内部各自套的那一层）退出就把 Runtime 丢掉，会把调用方辛苦建立的根缓存、以及
# 已持有的 Element 所属的会话状态一起清掉（第三方复核 2026-12-26 报的「建议」）。
_DEPTH = threading.local()


@contextlib.contextmanager
def com_apartment():
    """在当前线程建 COM 套间，退出时还原。可嵌套（``CoInitialize`` 计数）。

    嵌套时只有最外层退出才 ``drop_thread_runtime()``，所以
    ``with com_apartment(): root_element(); find_top_window(...); root_element()``
    里的两次 ``root_element()`` 仍然是同一个对象。
    """
    depth = getattr(_DEPTH, 'n', 0)
    comtypes.CoInitialize()
    _DEPTH.n = depth + 1
    try:
        yield
    finally:
        _DEPTH.n = depth
        if depth == 0:
            drop_thread_runtime()
        comtypes.CoUninitialize()


def root_element() -> Element:
    """桌面根元素（当前线程，需在 :func:`com_apartment` 里用）。

    桌面根是**进程内唯一且不变**的元素（除非 COM 套间变了），所以按 Runtime 记一份：
    ``GetRootElement`` 每次 ~0.02 ms，热路径（每个操作都从桌面起搜）里这是白花的。
    第一次返回的对象与之后返回的是同一个 ``Element``，别去改它的状态。
    """
    rt = thread_runtime()
    cached = getattr(rt, '_root_element', None)
    if cached is not None:
        return cached
    el = Element(rt, rt.root(), cached=False)
    try:
        rt._root_element = el
    except Exception:                        # noqa: BLE001  某些 Runtime 变体不允许挂
        pass
    return el


def warmup() -> bool:
    """在当前线程做一次「绑定类型库 + 取桌面根」的空转，返回是否成功。

    多线程并发采集前**先调一次**（哪个线程都行）：把 comtypes 首次生成类型库、
    ``CUIAutomation`` 首次创建的一次性成本付掉，避免首轮并发一起撞车 ——
    未预热时 4 线程冷启动实测 3/4 失败并抛裸 ``COMError(-2147467259)``（S-2）。
    顺带把冷启动那 ~50 ms 从你的计时里挪走。
    """
    try:
        with com_apartment():
            root_element()
        return True
    except Exception:                        # noqa: BLE001  预热失败由调用方决定怎么办
        return False


def root_children() -> list[Element]:
    """桌面直接子级，通常就是顶层窗口。调用方自己管 COM 上下文。

    **保持控件视图**，这一次不是「和树口径不一致」的疏漏：这份名册的对齐目标
    是执行端 ``Desktop(backend='uia').windows()``（pywinauto 用控件视图枚举），
    上游 :func:`root_children` 的消费者（``desktop_top_windows`` 数首层序号、
    ``verify_probe`` 归因）都要求「执行时会搜到的顺序」。跟着 raw 走，一旦桌面
    层多出一个非控件壳，首层 ``foundIndex`` 就会整体错一位。

    实测（2026-12-24，44 个顶层窗口）：控件视图 = raw 视图 = pywinauto，三份
    连顺序都一致 —— 当前无差异，但口径要按对齐目标选，不能按「看起来统一」选。
    """
    return root_element().children(cached=False)


def top_level() -> list[dict]:
    """一次问完顶层窗口的身份：``[{type, name, aid, class_name, runtime_id}]``。

    自带 COM 上下文，任一线程可调；任何一次读取失败都只影响那一个元素。
    读不到整体时返回空列表，由调用方降级提示，不猜。

    **代价是「枚举整个桌面」而不是「枚举 23 个窗口」**：本机实测 870 ms，其中
    803 ms 全花在 ``Progman``（桌面窗口）那一步的 provider 封送上，其余 22 个
    窗口合计不到 10 ms。老包的 ``GetChildren()`` 同样 872 ms —— 这是这台机器
    的环境事实，不是本实现的问题。只想问「某个窗口在不在」时用
    :func:`find_top_window`，别拿这个函数去判存在性。
    """
    out: list[dict] = []
    try:
        with com_apartment():
            for el in root_children():
                out.append({'type': _quiet(lambda: el.control_type_name),
                            'name': _quiet(lambda: el.name),
                            'aid': _quiet(lambda: el.automation_id),
                            'class_name': _quiet(lambda: el.class_name),
                            'runtime_id': _quiet(lambda: el.runtime_id)})
    except Exception:
        return []
    return out


def find_top_window(title: str) -> dict | None:
    """按顶层窗口名**精确**找一次；找不到返回 None。

    只发一次 ``FindFirst(Children)``（本机实测 9.7 ms）：拿这一个问题和
    「把桌面所有窗口枚举一遍」（870 ms，见 :func:`top_level`）比，差 90 倍。
    找的是精确同名窗口，子串/前缀匹配要自己用 :func:`top_level` 枚举后判断。
    """
    from .runtime import SCOPE_CHILDREN

    try:
        with com_apartment():
            hit = root_element().find_first(scope=SCOPE_CHILDREN, cached=False,
                                            name=title)
            if hit is None:
                return None
            return {'type': _quiet(lambda: hit.control_type_name),
                    'name': _quiet(lambda: hit.name),
                    'aid': _quiet(lambda: hit.automation_id),
                    'class_name': _quiet(lambda: hit.class_name),
                    'runtime_id': _quiet(lambda: hit.runtime_id)}
    except Exception:
        return None


def _quiet(getter):
    try:
        return getter()
    except Exception:
        return ''
