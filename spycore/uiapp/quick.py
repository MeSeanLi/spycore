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
import ctypes
from ctypes import wintypes
import threading

import comtypes

from . import diag
from .element import Element, _alive
from .errors import UiaStale
from .runtime import drop_thread_runtime, thread_runtime

# 本线程套间嵌套层数。``com_apartment()`` 可嵌套，但**只有最外层退出**才放掉本
# 线程 Runtime —— 内层（``find_top_window`` / ``root_children`` / ``top_level``
# 内部各自套的那一层）退出就把 Runtime 丢掉，会把调用方辛苦建立的根缓存、以及
# 已持有的 Element 所属的会话状态一起清掉（第三方复核 2026-12-26 报的「建议」）。
_DEPTH = threading.local()




__all__ = [
    'com_apartment',
    'element_from_cursor',
    'element_from_handle',
    'element_from_point',
    'find_top_window',
    'focused_element',
    'identify',
    'peek_at_cursor',
    'peek_at_point',
    'root_children',
    'root_element',
    'top_level',
    'rect_cross_check',
    'warmup',
    'win32_class_name',
    'win32_process_id',
    'win32_rect',
    'window',
]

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


def root_children(*, cached: bool = False) -> list[Element]:
    """桌面直接子级，通常就是顶层窗口。调用方自己管 COM 上下文。

    ``cached=True``（0.2.30）：走 ``FindAllBuildCache``，一次调用把每个窗口的
    16 项属性一起带回来，随后的 ``name`` / ``rect`` / ``automation_id`` 读的是
    元素自带缓存，不再逐项跨进程。**本机量到的数字不稳定**（同一份脚本连跑，
    默认路 110~524 ms、缓存路 122~231 ms，机器上同时有别的东西在跑），所以这里
    不写「快几倍」，只给可复跑的口径：``bench/root_roster_ab.py``，两栈各自独立
    进程、机器空载时跑才有意义。口径本身有测试守着（``test_roster_cached_live.py``：
    窗口数与顺序必须与默认路完全一致）。
    只要「列窗口 + 读几个属性」就传 True；只数个数、只要句柄就保持默认。

    **保持控件视图**，这一次不是「和树口径不一致」的疏漏：这份名册的对齐目标
    是执行端 ``Desktop(backend='uia').windows()``（pywinauto 用控件视图枚举），
    上游 :func:`root_children` 的消费者（``desktop_top_windows`` 数首层序号、
    ``verify_probe`` 归因）都要求「执行时会搜到的顺序」。跟着 raw 走，一旦桌面
    层多出一个非控件壳，首层 ``foundIndex`` 就会整体错一位。

    实测（2026-12-24，44 个顶层窗口）：控件视图 = raw 视图 = pywinauto，三份
    连顺序都一致 —— 当前无差异，但口径要按对齐目标选，不能按「看起来统一」选。

    **桌面根会整体失效**：窗口正在创建/销毁的那一瞬，``FindAllBuildCache`` 回
    ``UiaStale``（0x80040201，真机冒烟踩到过）。这不是调用方的错，所以这里清掉
    进程内缓存的桌面根、重取一次再试一次；**仍然失败就往外抛**，不静默降级成
    实时路 —— 否则你以为走了缓存，其实每次都逐项跨进程。
    """
    try:
        return root_element().children(cached=cached)
    except UiaStale:
        if not cached:
            raise
        getattr(thread_runtime(), '__dict__', {}).pop('_root_element', None)
        return root_element().children(cached=True)


def identify(el: Element) -> dict:
    """把一个元素压成纯数据 ``{type, name, aid, class_name, runtime_id}``。

    纯数据才能跨线程、跨进程传；任何一个字段读失败只影响它自己（空串）。
    顶层枚举、点位探测、句柄探测都用这一份口径。
    """
    return {'type': _quiet(lambda: el.control_type_name),
            'name': _quiet(lambda: el.name),
            'aid': _quiet(lambda: el.automation_id),
            'class_name': _quiet(lambda: el.class_name),
            'runtime_id': _quiet(lambda: el.runtime_id)}


# ---------------------------------------------------------------- 按点位 / 句柄取元素
#
# 两种契约，别混：
#   * ``element_from_*`` 返回**活的 Element**，和 :func:`root_element` 同一个约定 ——
#     必须在当前线程的 COM 上下文里（``with com_apartment():`` 或会话工作线程），
#     出了上下文对象就作废。要长期持有先 ``identify()`` 取数据。
#   * ``peek_at_*`` 自带 COM 上下文、返回**纯数据**，任何线程都能调，问完就放。

def element_from_point(x: int, y: int) -> Element | None:
    """屏幕坐标 ``(x, y)`` 处的元素（老库 ``ControlFromPoint``）。需在当前线程 COM 上下文里用。

    返回的是**最顶层命中**（UIA 的 ``ElementFromPoint``），可能是子控件也可能是窗口本身；
    不可见/点在桌面空白处返回 ``None``。一次跨进程调用，比「先枚举窗口再逐个搜」便宜得多。

    坐标在虚拟屏之外直接 ``None``：UIA 对屏外点会回**主屏桌面根**，那是假命中
    （老库照单全收，``ControlFromPoint(-1, -1)`` 会给你桌面根）。

    点解析原语不在本文件：真正发 ``ElementFromPoint`` 的地方只有
    :func:`spycore.uiapi.session.element_at_point` 和老链漏斗 ``live_access``，
    由 ``tests/test_atomic_policy.py`` 的 ``FunnelGuard`` 扫源码守住 ——
    这里只是库层的薄封装（屏内判定 + 转调）。
    """
    from spycore.uiapi.session import element_at_point   # 局部导入：不给 import quick 加依赖
    from .screen import contains_point, physical_coords

    x, y = int(x), int(y)
    if not contains_point(x, y):
        return None
    # ElementFromPoint 按调用线程的 DPI 感知级别解释 (x, y)：不感知时传入的物理像素
    # 会被当成逻辑坐标，125% 缩放下命中的是左上 1.25 倍处那个控件。这里钉住。
    with physical_coords():
        return element_at_point(thread_runtime(), x, y)


def element_from_cursor() -> Element | None:
    """当前光标下的元素（老库 ``ControlFromCursor``）。需在当前线程 COM 上下文里用。"""
    pos = _cursor_pos()
    if pos is None:
        return None
    return element_from_point(*pos)


def element_from_handle(hwnd: int) -> Element | None:
    """窗口句柄对应的元素（老库 ``ControlFromHandle``）。需在当前线程 COM 上下文里用。

    手上已有 HWND（``FindWindow``、进程主窗口、捕获到的窗口控件）时，这是拿到元素最快的一步：
    一次跨进程调用，不用从桌面往下搜。

    **句柄失效返回 ``None``**：非法句柄（``99999999``）、已关闭窗口的旧句柄、
    目标进程已退出，一律算「没有」（判据见 :func:`spycore.uiapp.errors.is_element_gone`）。
    权限问题（``0x80070005``）与参数错误仍抛翻译后的 ``UiaError``——那两种不是
    「没有」，静默成 ``None`` 会把真问题藏起来。
    """
    if not hwnd:
        return None
    rt = thread_runtime()
    try:
        raw = rt.uia.ElementFromHandle(int(hwnd))
    except Exception as exc:                  # noqa: BLE001
        from .errors import classify, is_element_gone
        if is_element_gone(exc):
            return None
        raise classify(exc, op='element_from_handle', detail=str(exc)) from exc
    raw = _alive(raw)
    return None if raw is None else Element(rt, raw)


def focused_element() -> Element | None:
    """当前键盘焦点元素（老库 ``GetFocusedControl``）。需在当前线程 COM 上下文里用。

    没有焦点元素、或取焦点的瞬间元素已被销毁，都返回 ``None``（同
    :func:`element_from_handle` 的「探针不抛」口径）；权限与参数错误照抛。
    """
    rt = thread_runtime()
    try:
        raw = rt.uia.GetFocusedElement()
    except Exception as exc:                  # noqa: BLE001
        from .errors import classify, is_element_gone
        if is_element_gone(exc):
            return None
        raise classify(exc, op='focused_element', detail=str(exc)) from exc
    raw = _alive(raw)
    return None if raw is None else Element(rt, raw)


def peek_at_point(x: int, y: int) -> dict | None:
    """自带 COM 上下文的点探：返回 :func:`identify` 的纯数据，任意线程可调。"""
    try:
        with com_apartment():
            el = element_from_point(x, y)
            return None if el is None else identify(el)
    except Exception:                         # noqa: BLE001  探一下失败就当没探到
        return None


def peek_at_cursor() -> dict | None:
    """自带 COM 上下文的「光标下是什么」：纯数据，任意线程可调。"""
    pos = _cursor_pos()
    if pos is None:
        return None
    return peek_at_point(*pos)


def _cursor_pos() -> tuple[int, int] | None:
    import ctypes
    from ctypes import wintypes

    class _P(ctypes.Structure):
        _fields_ = [('x', wintypes.LONG), ('y', wintypes.LONG)]

    point = _P()
    try:
        if not ctypes.windll.user32.GetCursorPos(ctypes.byref(point)):
            return None
    except Exception:                         # noqa: BLE001
        return None
    return int(point.x), int(point.y)


def window(title: str, *, cached: bool = False) -> Element | None:
    """按顶层窗口名**精确**取到**元素**（不是身份数据）；没有返回 ``None``。

    和 :func:`find_top_window` 的分工：那个返回 ``dict``（``identify`` 的五个字段），
    适合「判在不在 / 打日志」；要从这个窗口往下搜控件，需要的是**活元素**，用这个。

    两条路，按代价从低到高选（0.2.19 起）：

    1. **Win32 先问句柄**：``FindWindowW(None, title)`` 只比一遍顶层窗口标题，
       拿到句柄再 ``ElementFromHandle`` 一次。实测 **1.6 ms**。
    2. 句柄查不到、或拿到元素的 ``name`` 与要求不等（个别宿主窗口标题与 UIA
       ``Name`` 不一致），退回 ``FindFirst(Children)``：一次跨进程搜索，本机
       实测 27~28 ms、作者机 9.7 ms，耗时随桌面窗口数与 provider 封送开销走。

    这样「拿窗口」这件每个脚本第一步都要做的事，从 27 ms 降到 2 ms 以内；
    而口径不变——返回的仍是**精确同名**的顶层窗口元素。

    别用 :func:`top_level` 枚举整个桌面来找窗口——那一步实测 870 ms。

    精确同名匹配；子串/前缀要自己枚举判断。需在当前线程 COM 上下文里用
    （与其它返回 ``Element`` 的入口一致）。

    「找不到」回 ``None``；元素已失效（``UiaStale`` 一族）也回 ``None``——
    对调用方来说这就是「现在没有这个窗口」。**权限不足、参数错照样抛**
    （``UiaAccessDenied`` / ``UiaError``）：那些是故障，吞成「没有」会让上层
    永远查不出为什么找不到（外部复核 0.2.15 报告建议-③）。
    """
    from .errors import UiaStale, classify, is_element_gone, is_null_pointer
    from .runtime import SCOPE_CHILDREN

    if not cached and title:
        fast = _from_hwnd_by_title(title)
        if fast is not None:
            return fast
    try:
        return root_element().find_first(scope=SCOPE_CHILDREN, cached=cached,
                                         name=title)
    except Exception as exc:                  # noqa: BLE001  分类后决定吞还是抛
        if isinstance(exc, UiaStale) or is_element_gone(exc) or is_null_pointer(exc):
            return None
        raise classify(exc, op='quick.window') from exc


def _hwnd_by_title(title: str) -> int:
    """Win32 精确标题查顶层窗口句柄；没有返回 0。

    比 ``FindFirst(Children)`` 便宜两个数量级：它只比标题，不进 UIA、不跨进程
    封送（实测 0.03~0.1 ms）。只在**标题非空**时用——空标题会匹配到第一个
    无名窗口，那是假命中。
    """
    if not title:
        return 0
    try:
        return int(ctypes.windll.user32.FindWindowW(None, title))
    except Exception:                         # noqa: BLE001  查不到就当没有
        return 0


def _from_hwnd_by_title(title: str) -> Element | None:
    """Win32 句柄快路：句柄 → 元素，并**核对 name 与要求相等**。

    为什么要核对：Win32 的窗口标题与 UIA 的 ``Name`` 绝大多数时候相同，但不是
    同一份数据（个别宿主窗口的标题被改写、或被 UIA 换成显示名）。不核对就会
    把「标题像但 UIA 名字不同」的窗口当命中返回，调用方后续按名字复核必然对不上。
    """
    hwnd = _hwnd_by_title(title)
    if not hwnd:
        return None
    return _element_by_title(hwnd, title)


def _element_by_title(hwnd: int, title: str) -> Element | None:
    """已知句柄 → 元素，并核对 ``name``。句柄再查一遍的事留给调用方省掉。"""
    try:
        el = element_from_handle(hwnd)
    except Exception:                         # noqa: BLE001  快路失败就退回慢路
        diag.record('quick.hwnd_fastpath_fail')
        return None
    if el is None:
        return None
    try:
        if el.name == title:
            return el
    except Exception:                         # noqa: BLE001  读不到名字就退回慢路
        diag.record('quick.hwnd_fastpath_fail')
        return None
    return None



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
                out.append(identify(el))
    except Exception:
        return []
    return out


def _window_data(el, hwnd=None) -> dict:
    """``identify()`` + ``hwnd``：窗口找回来之后最常接着要的就是句柄。

    为什么单独加这个键而不改进 ``identify()``：``identify`` 是「纯身份数据」的公共口径
    （顶层枚举、点位探测都在用），给它塞一个 UIA 之外的字段会让那些调用方多读一次
    ``NativeWindowHandle``。只有「按标题找窗口」这条路本来就有句柄（快路是句柄反查），
    慢路也只多一次属性读，所以补在这里。

    ``hwnd`` 参数（0.2.25）：**快路已经知道句柄了就把句柄传进来**，别再读一次
    ``NativeWindowHandle``。WB 第六轮复核在自建 Win32 HWND Proxy 靶窗上量到
    「默认 dict 比 as_element 慢 2.206×」，其中就含这一次多余读；原生 provider 上
    单次读约 0.15 ms，这次省下来的是每次调用的固定开销。
    """
    data = identify(el)
    if hwnd is None:
        try:
            data['hwnd'] = int(el.native_window_handle)
        except Exception:                  # noqa: BLE001  读不到就给 0，不抛
            data['hwnd'] = 0
    else:
        data['hwnd'] = int(hwnd)
    return data


def find_top_window(title: str, *, as_element: bool = False):
    """按顶层窗口名**精确**找一次；找不到返回 ``None``。

    与 :func:`window` 同一套两条路（0.2.19 起）：先 Win32 拿句柄
    （``FindWindowW`` + ``ElementFromHandle``，实测 1.3~1.8 ms），句柄拿不到或
    ``name`` 与要求不符，再退回 ``FindFirst(Children)``（本机 27~28 ms）。
    比「把桌面所有窗口枚举一遍」（870 ms，见 :func:`top_level`）低三个数量级。
    找的是精确同名窗口，子串/前缀匹配要自己用 :func:`top_level` 枚举后判断。

    返回形态（0.2.24 起）：

    * 默认 ``dict``：``{type, name, aid, class_name, runtime_id, hwnd}``。
      ``hwnd`` 是新增键 —— 拿到窗口之后常要「按句柄截图 / 置前 / 交给别人」，
      没有它就得再调 :func:`window` 找一遍，白多一次 UIA 往返。
    * ``as_element=True``：直接返回**活元素**，与 :func:`window` 同一个东西。
      两个入口从此只是「要数据还是要元素」的差别，不用再记两套名字。

    ``as_element=True`` 时元素属于**调用线程的 COM 套间**：主线程没有显式写
    ``with com_apartment()`` 也能拿到活元素并读属性（隐式套间就够，WB 第六轮复核
    实测），但**不要跨线程复用** —— 跨线程读只会拿到一条 ``RuntimeWarning``
    （0.2.3 的护栏设计，不是硬错误），值对不对取决于隐式 marshaling，别赌。
    这里刻意不自建 ``com_apartment()``，因为临时上下文一关，返回的元素就作废了
    —— 那种「拿到手就是废的」比找不到更难查。要跨线程就先取默认 dict。

    代价（WB 实测，自建 Win32 HWND Proxy 靶窗上每个属性读约 20 ms 的极端环境）：
    默认 dict 比 ``as_element`` 慢 2.2×，因为 ``identify()`` 顺带读了 5 个属性。
    0.2.25 起快路把已知句柄直接复用，省掉重复的 ``NativeWindowHandle`` 读；
    原生 provider 上单次读约 0.15 ms，这点差距可以忽略，但「要数据还是要元素」
    这个选择本身还是要按用途选。
    """
    from .runtime import SCOPE_CHILDREN

    if title:
        hwnd = _hwnd_by_title(title)
        if hwnd:
            fast = _element_by_title(hwnd, title)
            if fast is not None:
                # 句柄从 Win32 来，是已知量；别再让 provider 读一次 NativeWindowHandle。
                return fast if as_element else _window_data(fast, hwnd)
    if as_element:
        try:
            return root_element().find_first(scope=SCOPE_CHILDREN, cached=False,
                                             name=title)
        except Exception:                  # noqa: BLE001  没有就是没有
            return None
    try:
        with com_apartment():
            hit = root_element().find_first(scope=SCOPE_CHILDREN, cached=False,
                                            name=title)
            if hit is None:
                return None
            return _window_data(hit)
    except Exception:
        return None


def _quiet(getter):
    try:
        return getter()
    except Exception:
        return ''


# ---------------------------------------------------- Win32 捷径（1.1.0）
#
# 窗口级的信息（矩形 / 类名 / 进程）走 Win32 是本机调用，比问 provider 便宜一个
# 数量级；但**绕开 UIA 就等于绕开了它的口径**，所以每条捷径都配一次对账：
# 与 UIA 不一致就打一笔 ``diag``，不静默采信 —— 0.8.x「读不到就回默认值」
# 把失效伪装成正常，就是这么埋下的。

_u32 = None


def _user32():
    global _u32
    if _u32 is None:
        _u32 = ctypes.WinDLL('user32', use_last_error=True)
    return _u32


def win32_rect(hwnd: int):
    """窗口矩形 ``(left, top, right, bottom)``；句柄不在了返回 ``None``。

    纯 Win32（``GetWindowRect``），不产生 COM 往返。只对**窗口级**句柄有意义：
    子控件没有自己的 HWND，问它拿到的是所在窗口的矩形（这与 UIA 的
    ``BoundingRectangle`` 不是一回事，别混用）。
    """
    hwnd = int(hwnd or 0)
    if hwnd <= 0:
        return None
    rect = wintypes.RECT()
    if not _user32().GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rect)):
        diag.record('win32.hwnd_unreadable')
        return None
    return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))


def win32_class_name(hwnd: int) -> str:
    """窗口类名（``GetClassNameW``）；读不到返回空串。"""
    hwnd = int(hwnd or 0)
    if hwnd <= 0:
        return ''
    buf = ctypes.create_unicode_buffer(256)
    got = _user32().GetClassNameW(ctypes.c_void_p(hwnd), buf, 256)
    if not got:
        diag.record('win32.hwnd_unreadable')
        return ''
    return buf.value


def win32_process_id(hwnd: int) -> int:
    """窗口所属进程 id（``GetWindowThreadProcessId``）；读不到返回 0。"""
    hwnd = int(hwnd or 0)
    if hwnd <= 0:
        return 0
    pid = wintypes.DWORD()
    _user32().GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    return int(pid.value)


def rect_cross_check(element):
    """窗口元素的矩形：读 UIA 的，再与 Win32 对一遍，不一致就打标。

    返回 UIA 那份（**UIA 是权威**：它知道的是元素，不只是窗口）。Win32 只用来
    发现「口径分叉」——两边不一致说明 DPI 上下文或遮罩状态有异常，那一笔
    ``win32.rect_mismatch`` 就是唯一的线索，别让它静默过去。
    """
    uia = tuple(element.rect)
    try:
        hwnd = int(element.native_window_handle or 0)
    except Exception:                      # noqa: BLE001  读不到句柄就没法对账
        diag.record('win32.hwnd_unreadable')
        return uia
    got = win32_rect(hwnd)
    if got is None:
        return uia
    if got != uia:
        diag.record('win32.rect_mismatch')
    return uia
