"""鼠标位置 → 纯数据控件身份；界面线程不碰 UIA。

这一层的唯一职责是**把一次跨进程 UIA 探测压成可安全过线程边界的数据**。
界面只提交坐标，拿回 :class:`LiveHit`，不再持有 ``Control``、不再读
``Name`` / ``BoundingRectangle``。真正要拿活元素建树时，由捕获线程按
:class:`TargetSeed` 自己重建；这样元素从创建到使用始终在同一个套间里。

因此本模块不 import 主程序，主程序也不把 ``LazyTree`` / ``Capture`` 传进来。
"""
from __future__ import annotations

from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import threading
import time

from . import atomic
from .com_runtime import ComWorker
from .uiapp.element import Element
from .uiapp.errors import is_null_pointer
from .uiapp.runtime import thread_runtime
from .uiapp.screen import contains_point
from .verdict import has_area as _has_area, _overlap_area  # 几何原语单一事实来源


Rect = tuple[int, int, int, int]


def _rect(ctl):
    """元素矩形 ``(left, top, right, bottom)``；失败返回 None。

    口径已由 :func:`spycore.uiapp.props.normalize` 统一（实时 RECT 与缓存
    宽高两种源头都归一成 right/bottom），这里不再自己判字段。
    """
    try:
        return ctl.rect
    except Exception:
        return None


def _rid(ctl):
    try:
        return tuple(ctl.runtime_id or ())
    except Exception:
        return ()


def _element_from_point(x, y):
    """屏幕坐标 → 实时 :class:`Element`；该点没有元素时返回 None。"""
    if not contains_point(x, y):          # 没有显示器覆盖的坐标，UIA 会回主屏桌面
        return None
    rt = thread_runtime()
    point = wintypes.POINT(int(x), int(y))   # 只接受 POINT 实例，元组会抛 ArgumentError
    try:
        raw = rt.uia.ElementFromPoint(point)
    except Exception:
        return None
    if raw is None or is_null_pointer(raw):
        return None
    return Element(rt, raw)


def type_key(name):
    """控件类型名比对键：``Window`` 与 ``WindowControl`` 视作同一类型。

    过渡期用：树侧 ``gcs.lazy_tree`` 还在用 uiautomation 的 ``...Control``
    拼法，新层用标准名。等树侧也落到 uiapp 上，本函数连同调用点一并删掉。

    公开给跨层比对用：桌面名册（``gcs.locator_render.desktop_top_windows``）
    读的是 UIA 标准名（``Window``），树侧节点是 ``WindowControl``，两边不
    过同一个键就一条也比不上 —— 首层序号会恒为 0，报「目标不在名册里」。
    """
    key = str(name or '').strip().lower()
    return key[:-7] if key.endswith('control') else key


# ── 沉浸界面判定与矩形：撒谎精化 ─────────────────────────────────────────
# 实测（2026-12-06 band 全景探针 + 开始菜单定向探针）：普通窗口 band=1、
# 普通 topmost=2、AC=4、任务栏=6、开始菜单=6、explorer tooltip/
# ForegroundStaging=16 —— band 语义按值分档，**不能**用 band>2 一刀切
# （16 系系统工具段，常驻）。任务栏 band=6 落在沉浸区间内：副作用是
# 卡片避开任务栏条带，而任务栏矩形诚实且整宽，两侧放不下自然降级回
# 光标跟随，无害。沉浸 UI 的 band 落在 3~15（AC=4、开始菜单=6 实测）。
# CoreWindow 是 XAML 沉浸 UI 的统一宿主类，本身就是窗口名无关的通用
# 判据；Text Input 不再按名排除 —— 它矩形小且诚实，被判沉浸也只是
# 让卡片避开底部小条，无害。
#: 沉浸段 band 区间（含端点）；16+ 是系统工具段，排除
IMMERSIVE_BAND_MIN = 3
IMMERSIVE_BAND_MAX = 15
#: rect 面积超过判定基准面积这个比例视为撒谎
#: （基准 = root 所属显示器面积，单屏时等于虚拟屏面积）
LYING_RATIO = 0.55
#: 诚实子级的面积上限（占判定基准面积比例）
HONEST_RATIO = 0.85
#: 离群剔除：单个子级独占把并集某条边撑出的量占对应边长的比例上限
TRIM_RATIO = 0.15
#: 离群件与其余子级并集的最小重叠占比 —— 确证它是「叠在主体上的
#: 隐形层」而非并列可见的第二面板（防误伤搜索面板真正展开的布局）
TRIM_OVERLAP = 0.5
#: 精化结果的缓存寿命（秒）
REFINE_TTL = 5.0

_u32 = ctypes.windll.user32
_band_buf = ctypes.c_uint(0)


def is_immersive_band(band):
    """band 值 → 是否沉浸段；None（查不到）不算。"""
    return band is not None and IMMERSIVE_BAND_MIN <= band <= IMMERSIVE_BAND_MAX


def band_of(hwnd):
    """GetWindowBand 官方 API；失败/无句柄返回 None。"""
    if not hwnd:
        return None
    try:
        if _u32.GetWindowBand(ctypes.c_void_p(hwnd),
                              ctypes.byref(_band_buf)) == 0:
            return None
        return _band_buf.value
    except Exception:
        return None


def screen_area():
    """虚拟屏面积；查询失败返回 0（调用方跳过精化）。"""
    try:
        u32 = ctypes.windll.user32
        return (u32.GetSystemMetrics(78) * u32.GetSystemMetrics(79)) or 0
    except Exception:
        return 0


class _MonitorInfo(ctypes.Structure):
    """GetMonitorInfoW 的 MONITORINFO（cbSize + 两个 RECT + flags）。"""
    _fields_ = [('cbSize', wintypes.DWORD),
                ('rcMonitor', wintypes.RECT),
                ('rcWork', wintypes.RECT),
                ('dwFlags', wintypes.DWORD)]


def monitor_area(hwnd):
    """hwnd 所属显示器的像素面积；无句柄/查询失败返回 0（回退虚拟屏）。

    双屏下虚拟屏是两块显示器之和：单块沉浸矩形只占 50% < LYING_RATIO，
    用虚拟屏做基准会把撒谎矩形误判成「诚实」、精化根本不触发。基准改用
    root 所属显示器后，单屏下 virtual == monitor，行为不变。
    """
    if not hwnd:
        return 0
    try:
        u32 = ctypes.windll.user32
        # 64 位下必须显式声明 HMONITOR，默认 c_int 会截断句柄导致查询失败
        u32.MonitorFromWindow.restype = wintypes.HMONITOR
        u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR,
                                        ctypes.POINTER(_MonitorInfo)]
        u32.GetMonitorInfoW.restype = wintypes.BOOL
        hmon = u32.MonitorFromWindow(wintypes.HWND(hwnd), 2)  # 2=NEAREST
        if not hmon:
            return 0
        info = _MonitorInfo()
        info.cbSize = ctypes.sizeof(_MonitorInfo)
        if not u32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return 0
        rc = info.rcMonitor
        return (rc.right - rc.left) * (rc.bottom - rc.top) or 0
    except Exception:
        return 0


class _FileTime(ctypes.Structure):
    """GetProcessTimes 的 FILETIME（两个 DWORD）。"""
    _fields_ = [('low', wintypes.DWORD), ('high', wintypes.DWORD)]


def window_identity(hwnd):
    """hwnd 的进程代次身份 ``(pid, 进程创建 ticks)``；失败/无句柄返回 None。

    B-3 强修：RDP 重连 / 显示器热插拔 / explorer 重启会让 hwnd 数值被
    **另一个进程**复用；此时撒谎 rect 相同（都是整块显示器）、RuntimeId
    ``(42, hwnd)`` 也相同，只有进程创建时刻是不可伪造的代次锚点。
    候选排除（均已探针实测）：RuntimeId 由 hwnd 推导随复用；comtypes
    元素指针每次 ControlFromHandle 重建包装就变；pid/tid 同进程多窗口共用。
    查询走纯 Win32（OpenProcess + GetProcessTimes，约 8us），零 UIA COM。
    """
    if not hwnd:
        return None
    try:
        u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
        pid = wintypes.DWORD()
        tid = u32.GetWindowThreadProcessId(wintypes.HWND(hwnd),
                                           ctypes.byref(pid))
        if not tid or not pid.value:
            return None
        h = k32.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFO
        if not h:
            return None
        try:
            created, ignored = _FileTime(), _FileTime()
            ok = k32.GetProcessTimes(h, ctypes.byref(created),
                                     ctypes.byref(ignored), ctypes.byref(ignored),
                                     ctypes.byref(ignored))
            if not ok:
                return None
            return (pid.value, (created.high << 32) | created.low)
        finally:
            k32.CloseHandle(h)
    except Exception:
        return None


def is_lying_rect(rect, basis_px):
    """rect 覆盖大半判定基准 → 撒谎（UIA/Win32 对沉浸宿主都会这样）。

    ``basis_px`` 是判定基准面积：单屏=虚拟屏，多屏=root 所属显示器面积。
    """
    if not _has_area(rect) or basis_px <= 0:
        return False
    return (rect[2] - rect[0]) * (rect[3] - rect[1]) > LYING_RATIO * basis_px


def union_rect(rects):
    """矩形并集包围盒；空集返回 None。"""
    rects = [r for r in rects if _has_area(r)]
    if not rects:
        return None
    return (min(r[0] for r in rects), min(r[1] for r in rects),
            max(r[2] for r in rects), max(r[3] for r in rects))


def trim_outlier_rects(rects):
    """剔除把并集边独占撑出的「隐形叠层」矩形，返回保留列表。

    开始菜单实测（2026-12-06 定向探针）：隐藏的搜索面板
    WindowControl('搜索') rect=(48,400)-(832,1080)，右缘比可见菜单
    (648) 独占多出 184px、下缘伸进任务栏，面积仅占屏 25.7%（低于
    HONEST_RATIO 被当诚实子级）→ 诚实并集被撑大 → 提示卡被推到
    832 之外压住自家主窗。判据：去掉单个矩形后并集某条边回收超过
    TRIM_RATIO × 对应边长，**且**该矩形与其余并集的重叠占自身面积
    ≥ TRIM_OVERLAP（证明是叠在主体上的隐形层；并列可见的双面板
    互不重叠，不会被误伤），逐个剔除直到稳定。最后一个矩形永不剔
    （其余为空跳过），保证不会剔空。
    """
    kept = [r for r in rects if _has_area(r)]
    for _ in range(len(kept)):
        whole = union_rect(kept)
        if whole is None:
            break
        w = whole[2] - whole[0]
        h = whole[3] - whole[1]
        victim = None
        for i, r in enumerate(kept):
            rest = union_rect([q for j, q in enumerate(kept) if j != i])
            if rest is None:
                continue
            stretch_h = max(rest[0] - whole[0], whole[2] - rest[2])
            stretch_v = max(rest[1] - whole[1], whole[3] - rest[3])
            if stretch_h <= TRIM_RATIO * w and stretch_v <= TRIM_RATIO * h:
                continue
            area = (r[2] - r[0]) * (r[3] - r[1])
            if area > 0 and \
                    _overlap_area(r, rest) / float(area) >= TRIM_OVERLAP:
                victim = i
                break
        if victim is None:
            break
        del kept[victim]
    return kept


def _refine_immersive(root, basis_px):
    """下钻两层收集诚实子级矩形，剔隐形叠层后取并集推真实面板边界。

    ``basis_px`` 与 :func:`is_lying_rect` 用同一判定基准，避免双屏下
    撒谎判据已切到显示器、诚实阈值却仍按虚拟屏的半套口径。
    """
    honest = []
    stack = [(root, 0)]
    while stack:
        ctl, depth = stack.pop()
        if depth >= 2:
            continue
        try:
            children = ctl.children(cached=False)
        except Exception:
            continue
        for ch in children:
            r = _rect(ch)
            if _has_area(r):
                a = (r[2] - r[0]) * (r[3] - r[1])
                if a <= HONEST_RATIO * basis_px:
                    honest.append(r)
            stack.append((ch, depth + 1))
    return union_rect(trim_outlier_rects(honest))


def _point_in(rect, x, y):
    return rect[0] <= x < rect[2] and rect[1] <= y < rect[3]


class ImmersiveRegionPolicy:
    """沉浸界面的可信矩形策略：判定 → 撒谎检测 → 下钻 → 剔除 → 缓存。

    五层实测依据（band 全景探针 + 开始菜单定向探针）都落在模块级纯函数
    与常量里；这里只负责按序编排并持有 TTL 缓存。``probe_point`` 只问
    一句 :meth:`region_for`，不再自己组织判据。时钟、屏面积、显示器面积、
    窗口代次查询可注入，便于回放「命中 / TTL / 点守门 / 跨屏 / 代次复用」时序。
    """

    def __init__(self, ttl=REFINE_TTL, clock=time.monotonic,
                 monitor_area_fn=monitor_area, identity_fn=window_identity):
        self._ttl = ttl
        self._clock = clock
        self._monitor_area = monitor_area_fn
        self._identity = identity_fn
        # root_key -> (refined_rect, cached_at, lying_rect, identity)；COM 线程专用
        self._cache = {}

    @staticmethod
    def is_root(root, root_hwnd):
        """band 问系统（权威、名无关），CoreWindow 类名兜底旧系统/无句柄。

        band 覆盖未来任何新增沉浸界面；CoreWindow 是 XAML 沉浸 UI
        （AC / 开始菜单 / 搜索 / 输入面板）的统一宿主类。
        """
        if is_immersive_band(band_of(root_hwnd)):
            return True
        try:
            return str(root.class_name or '') == 'Windows.UI.Core.CoreWindow'
        except Exception:
            return False

    def region_for(self, root, root_hwnd, root_key, x, y, screen_px=None):
        """命中点所在沉浸界面的**可信**矩形；非沉浸 / 拿不到返回 None。

        root 矩形诚实（AC 实测）直接用；撒谎（开始菜单 CoreWindow 报整屏，
        UIA/Win32 双双如此）查缓存，缓存陈旧或不含命中点才下钻精化；
        精化失败退回撒谎 rect —— 定位层两侧放不下会自然降级，不会硬塞
        出半张被盖的卡。
        """
        if not self.is_root(root, root_hwnd):
            return None
        if screen_px is None:
            screen_px = screen_area()
        if screen_px <= 0:
            return None
        # 判定基准 = root 所属显示器（双屏下不能用虚拟屏总面积）；
        # 无句柄/查询失败回退虚拟屏，单屏行为不变。
        basis_px = self._monitor_area(root_hwnd) or screen_px
        r = _rect(root)
        if not _has_area(r):
            return None
        if not is_lying_rect(r, basis_px):
            return r
        cached = self._cache.get(root_key) if root_key else None
        # 案 D：撒谎 rect 一变（换位/缩放/hwnd 复用落不同屏）即作废旧精化；
        # 这是每帧已读的 r，比对零额外 COM。
        # B-3：再比进程代次 —— hwnd 数值被另一个进程复用时 rect/RuntimeId
        # 都相同，但 (pid, 创建时刻) 必变，旧精化作废。查询在命中分支内，
        # 仅缓存命中时发生（纯 Win32 约 8us），不在 miss 的高频路径上。
        identity = None
        if cached is not None and cached[2] == r \
                and cached[1] > self._clock() - self._ttl \
                and _point_in(cached[0], x, y):
            identity = self._identity(root_hwnd)
            if cached[3] == identity:
                return cached[0]
        refined = _refine_immersive(root, basis_px)
        # B-5：('rid',()) 是失败哨兵不写缓存。身份查不到时仍写缓存（identity=None），
        # 但下次命中也会重查为 None 而命中——这是查询失败时的保守回退。
        if refined is not None and root_key and root_key != ('rid', ()):
            if identity is None:
                identity = self._identity(root_hwnd)
            self._cache[root_key] = (refined, self._clock(), r, identity)
        return refined if refined is not None else r


_IMMERSIVE_POLICY = ImmersiveRegionPolicy()   # COM 线程专用，单实例


def _safe_type(ctl):
    """控件类型标准名（``Window`` / ``Button``…）；读不到返回空串。"""
    try:
        return str(ctl.control_type_name or '')
    except Exception:
        return ''


def _offscreen(ctl):
    """UIA IsOffscreen → 策略层三态；读不到按「未知」处理，不冒充可见。"""
    try:
        v = ctl.is_offscreen
    except Exception:
        return None
    if v is None:
        return None
    return bool(v)


@dataclass(frozen=True)
class LiveHit:
    """一次鼠标探测的纯数据结果；生命周期只在界面手里，不带 COM 指针。"""

    x: int
    y: int
    rect: Rect | None = None
    control_type: str = ''
    name: str = ''
    automation_id: str = ''
    class_name: str = ''
    runtime_id: tuple = ()
    process_id: int = 0
    native_handle: int = 0
    root_hwnd: int = 0
    root_type: str = ''
    root_name: str = ''
    root_key: tuple = ()
    immersive_rect: Rect | None = None
    valid: bool = False
    ours: bool = False
    error: str = ''

    @property
    def key(self):
        """同一控件在鼠标微动时保持稳定的键；不依赖元素指针。"""
        return (self.runtime_id, self.rect, self.control_type,
                self.name, self.automation_id, self.class_name)


@dataclass(frozen=True)
class TargetSeed:
    """捕获线程重建目标所需的最小信息；不包含任何 UIA 对象。"""

    point: tuple[int, int]
    rect: Rect | None
    control_type: str
    root_hwnd: int = 0
    root_name: str = ''


@dataclass(frozen=True)
class RecoverSpec:
    """刷新时按上次的树路径与采集矩形重认目标；路径节点必须是纯数据行。"""

    path: tuple
    rect: Rect | None
    control_type: str


def _root_of(ctl):
    """沿父链找顶层窗口；不把桌面本身当窗口。只在 COM 线程里调用。"""
    try:
        desktop_rid = _rid(Element(thread_runtime(), thread_runtime().root()))
    except Exception:
        desktop_rid = ()
    cur = ctl
    for _ in range(128):
        try:
            parent = cur.parent()
        except Exception:
            break
        if parent is None:
            break
        parent_rid = _rid(parent)          # 每层只读一次 rid：判断桌面 + 判空共用
        if desktop_rid and parent_rid == desktop_rid:
            break
        if not parent_rid:
            # 无 RuntimeId 的中间壳层不是终点：早期版本在这里 break，
            # 会把子级当成顶层窗口返回。继续沿父链走，128 次上限兜底。
            cur = parent
            continue
        cur = parent
    return cur


def refine_to_atomic(ctl, x, y, budget=atomic.BUDGET, max_levels=atomic.MAX_LEVELS):
    """从命中元素往下走，取「包含该点」的最小不可分割控件。

    策略本体在 :mod:`spycore.atomic`（总纲一条：看得见的优先，镜像
    副本出局，分不出真假不误杀；容器型才往下钻、标签保护、更深>
    更小>有名字、预算封顶）；这里只是活元素侧的薄适配器，把 UIA
    ``Control`` 的六个属性读法接上去，并接终点守门（FromPoint 直接
    命中隐藏镜像格时上爬可见祖先重选）。树侧
    :meth:`LazyTree.drill_point` 用同一份策略 —— 改判据只改
    :mod:`spycore.atomic`，两端一致性由 ``tests/test_atomic_policy.py``
    钉死。
    """
    if ctl is None:
        return None

    def descend(start):
        return atomic.atomic_descend(
            start, x, y,
            children_of=lambda node: node.children(cached=False),
            rect_of=_rect,
            name_of=lambda node: str(node.name or ''),
            type_of=_safe_type,
            aid_of=lambda node: str(node.automation_id or ''),
            offscreen_of=_offscreen,
            budget=budget, max_levels=max_levels)

    best, _, _, _chain = atomic.ensure_visible(
        ctl, x, y, descend,
        parent_of=lambda node: node.parent(),
        off_of=_offscreen, rect_of=_rect)
    return best


def resolve_point_granularity(point, rect, control_type):
    """「点 → 活元素」的唯一漏斗：命中 + 原子细化 + 粒度对齐。

    采集时记下的 rect/粒度是「最小原子控件」的；这里 ControlFromPoint
    拿到的却常是 provider 愿意给的容器（任务管理器的行）——先按点细化
    回同一个格子，再对粒度，否则 same_granularity 沿父链永远找不到采集
    时记下的那个矩形。种子重建（:func:`resolve_seed`）与刷新重认
    （``Capture._recover``）都从这里走；新增点解析入口必须过这个漏斗，
    守卫测试（``tests/test_atomic_policy.py`` 的 FunnelGuard）会把
    ``ControlFromPoint`` 挡在 :mod:`spycore.live_access` 之外。
    """
    try:
        ctl = _element_from_point(int(point[0]), int(point[1]))
    except Exception:
        return None
    if ctl is None:
        return None
    ctl = refine_to_atomic(ctl, point[0], point[1])
    return same_granularity(ctl, rect, control_type)


def probe_point(x, y, own_pid):
    """在工作线程里做一次完整探测，返回纯数据。

    先排除本进程窗口（提示卡本身就在鼠标旁边），再要求至少一个真实身份
    证据（面积 / 窗口句柄 / RuntimeId），否则 ``valid=False``。界面拿到
    这个结果时不需要再问任何属性。
    """
    try:
        ctl = _element_from_point(int(x), int(y))
    except Exception as exc:
        return LiveHit(int(x), int(y), error=str(exc))
    if ctl is None:
        return LiveHit(int(x), int(y), error='ElementFromPoint 返回空')
    # 最小原子控件：provider 只交容器（任务管理器的行）时，按几何往下
    # 走到包含该点的最小子控件。原子命中时零子级枚举，几乎零开销。
    ctl = refine_to_atomic(ctl, x, y)
    rect = _rect(ctl)
    ctype = _safe_type(ctl)
    pid = ctl.process_id
    ours = bool(own_pid and pid == own_pid)
    hwnd = ctl.native_window_handle
    rid = _rid(ctl)
    name = str(ctl.name or '')
    aid = str(ctl.automation_id or '')
    cls = str(ctl.class_name or '')
    valid = (not ours) and (_has_area(rect) or hwnd or rid)
    root = _root_of(ctl)
    root_hwnd = root.native_window_handle
    root_type = _safe_type(root)
    root_name = str(root.name or '')
    root_key = ('hwnd', root_hwnd) if root_hwnd else ('rid', _rid(root))
    # 沉浸判定只服务于提示卡避让（描边画不出是 Z-Band 盖住，与本判定无关）。
    # band 问系统（名无关、未来新界面自动覆盖），类名 CoreWindow 兜底；
    # 矩形撒谎时下钻精化、TTL 缓存的全部编排在策略对象里，这里只问一句。
    immersive_rect = None
    try:
        immersive_rect = _IMMERSIVE_POLICY.region_for(
            root, root_hwnd, root_key, int(x), int(y))
    except Exception:
        immersive_rect = None
    return LiveHit(
        int(x), int(y), rect, ctype, name, aid, cls, rid, pid, hwnd,
        root_hwnd, root_type, root_name, root_key, immersive_rect,
        valid, ours,
        '' if valid else ('本进程窗口' if ours else '没有可用的控件身份'))


def same_granularity(ctl, rect, control_type):
    """把点到的深层元素还原成采集时的粒度；只在捕获线程里调用。"""
    if ctl is None:
        return None
    if not _has_area(rect):
        return ctl
    area = (rect[2] - rect[0]) * (rect[3] - rect[1])
    best, best_gap, cur = None, None, ctl
    for _ in range(12):
        if cur is None:
            break
        r = _rect(cur)
        if _has_area(r):
            if control_type and type_key(_safe_type(cur)) == type_key(control_type):
                return cur
            gap = abs((r[2] - r[0]) * (r[3] - r[1]) - area)
            if best_gap is None or gap < best_gap:
                best, best_gap = cur, gap
        try:
            cur = cur.parent()
        except Exception:
            cur = None
    return best


def resolve_seed(seed):
    """在捕获线程的套间里，把坐标/粒度重建为活元素。

    走 :func:`resolve_point_granularity` 这条唯一漏斗
    （命中 + 原子细化 + 粒度对齐），与刷新重认同一条链。
    """
    return resolve_point_granularity(seed.point, seed.rect, seed.control_type)


_LIVE_WORKER = None
_LIVE_LOCK = threading.Lock()


def live_worker():
    """悬停探测专用 STA；和属性读数、复核队列彼此隔离。"""
    global _LIVE_WORKER
    with _LIVE_LOCK:
        if _LIVE_WORKER is None:
            _LIVE_WORKER = ComWorker()
        return _LIVE_WORKER


def shutdown_live_worker():
    global _LIVE_WORKER
    with _LIVE_LOCK:
        worker = _LIVE_WORKER
    if worker is None:
        return
    worker.close()
    with _LIVE_LOCK:
        if _LIVE_WORKER is worker:
            _LIVE_WORKER = None


def taskbar_seed():
    """任务栏的纯 Win32 种子：不 import UIA、不碰 COM，启动兜底用。

    只取 Shell_TrayWnd 的矩形与中心点；真正的 TaskBarControl 由捕获线程
    在它自己的套间里按点重建。找不到任务栏返回 None。
    """
    try:
        user32 = ctypes.WinDLL('user32', use_last_error=True)
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND
        user32.GetWindowRect.argtypes = [wintypes.HWND,
                                         ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        hwnd = user32.FindWindowW('Shell_TrayWnd', None)
        if not hwnd:
            return None
        r = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return None
        rect = (int(r.left), int(r.top), int(r.right), int(r.bottom))
        if not _has_area(rect):
            return None
        point = ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)
        return TargetSeed(point, rect, 'WindowControl', int(hwnd), '任务栏')
    except Exception:
        return None
