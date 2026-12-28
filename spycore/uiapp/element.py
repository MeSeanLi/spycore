"""元素对象：实时值与缓存值共用一种类型。

两种取数模式，靠 ``cached`` 开关区分，属性名完全一致：

- ``cached=False``：每次读属性走一次跨进程 COM 调用。适合「只要一两个属性」的轻查询。
- ``cached=True``：值来自 ``FindAllBuildCache`` 建好的缓存，读属性是纯内存。适合建树、导出、对账。

**不要**用缓存模式去读未加入缓存请求的属性——那会直接抛异常，这是有意的：
悄悄退化成实时读取，性能问题就会以「偶尔卡一下」的形式藏起来。
"""

from __future__ import annotations

import os
import threading
import time
import warnings

from .errors import (UiaAccessDenied, UiaError, UiaPatternUnsupported, UiaStale, is_invalid_arg,
                     UiaWrongThread, classify, is_no_clickable_point, is_null_pointer)
from .patterns import PATTERN_IDS, interface_name, pattern_id as pattern_id_of
from .props import (EXTRA_PROPERTY_IDS, PID_IS_CONTROL_ELEMENT,
                    PID_NATIVE_WINDOW_HANDLE, PROPERTY_IDS,
                    control_type_id, control_type_legacy_name, control_type_name,
                    default_for, live_value, normalize)
from .runtime import SCOPE_CHILDREN, SCOPE_DESCENDANTS, Runtime
from .screen import _at_target_context, physical_coords

# 跨线程使用 Element 时是「提醒」还是「直接拒绝」。默认提醒：老代码里确有
# 拿去做隐式 marshaling 的用法，一刀切抛异常会把它们全打断。
_STRICT_THREAD = os.environ.get('SPYCORE_STRICT_THREAD', '') in ('1', 'true', 'yes')

# 一次 FindAll 回 NULL 数组时最多再问几次、第 n 次前退避多久（秒）。高频自绘、树
# 一直在动的窗口（资源监视器就是）会偶发 NULL，但那不等于「没命中」。
_NULL_ARRAY_TRIES = 3
_NULL_ARRAY_BACKOFF = 0.02

# rect 的热路径直接用 pid 常量与私有哨兵：``_get`` 每次都要走 dict 查表 +
# normalize，对「几乎每帧都读」的矩形来说太贵（0.2.31 量到约 16µs/次）。
#: 读属性时对 E_INVALIDARG 的有界重试次数（含首次）。
INVALID_ARG_ATTEMPTS = 3

PID_RECT = PROPERTY_IDS['rect']
_MISSING = object()




__all__ = [
    'Element',
]

def _alive(raw):
    """NULL 指针归一成 ``None``。

    comtypes 在「没有子级 / 没有父 / 没有下一个兄弟」时交回的是**值为 NULL
    的指针对象**，不是 ``None``：``raw is None`` 为假、``bool(raw)`` 为假。
    老代码到处用 ``is not None`` 判空，结果是每个叶子都被当成有子级、每个
    根都被当成有父。归一化只在这里做一次，调用方只认 ``None``。
    """
    if raw is None:
        return None
    try:
        return raw if bool(raw) else None
    except Exception:                        # noqa: BLE001  指针已失效
        return None


def _range_text(pattern) -> str:
    """TextPattern 正文。``GetText(-1)`` 是「全文」，个别 provider 拒收该参数，
    退回无参调用（老包就是这么调的）。"""
    rng = pattern.DocumentRange
    try:
        got = rng.GetText(-1)
    except TypeError:
        got = rng.GetText()
    return '' if got is None else str(got)


def _value_of(pattern) -> str:
    """ValuePattern 的当前值。

    comtypes 把 ``[propget] Value`` 也叫 **``CurrentValue``**（跟 ``Current*``
    一批访问器同名），直接读 ``pattern.Value`` 在任何 provider 上都是
    ``AttributeError: Value None``。两种命名都试，谁在就用谁。
    """
    for member in ('CurrentValue', 'Value'):
        getter = getattr(pattern, member, None)
        if getter is None:
            continue
        got = getter() if callable(getter) else getter
        return '' if got is None else str(got)
    raise AttributeError('ValuePattern 既没有 CurrentValue 也没有 Value')


def _clip(text: str, limit: int) -> str:
    """超长截断：只在 ``limit > 0`` 时动手，结尾补省略号。"""
    if limit and len(text) > limit:
        return text[:limit] + '…'
    return text


def _process_alive(pid: int) -> bool:
    """进程还在不在（不依赖 UIA）：``OpenProcess`` 打开成功即活。

    打不开且错误码是 ``ERROR_ACCESS_DENIED (5)`` 时也算活 —— 那正是「受保护进程」，
    它确实在跑，只是不让我们问。其余失败（``ERROR_INVALID_PARAMETER``，进程已退出）
    算死。这条判据只在出错路径上用，不开进程句柄以外的动作。
    """
    if pid <= 0:
        return False
    import ctypes
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if handle:
        kernel32.CloseHandle(handle)
        return True
    return ctypes.get_last_error() == 5      # ERROR_ACCESS_DENIED：在跑，只是不给开


def _is_window(hwnd: int) -> bool:
    """这个原生句柄现在还是不是一个窗口（``IsWindow``，本机调用，无跨进程）。"""
    if hwnd <= 0:
        return False
    import ctypes
    return bool(ctypes.windll.user32.IsWindow(hwnd))


def hwnd_gone(element) -> bool:
    """元素对应的原生 HWND 已被销毁、而进程还在？（外部验收 S1-1）

    为什么需要这一条：Win32 provider 面对**已销毁**的 HWND 不抛 COM 异常，而是
    照常回一串默认值 —— 名字空串、矩形全零、``IsEnabled`` 真。于是「元素没了」
    被读成「元素正常但属性为空」，``same()`` 回 False，``wait_gone`` 永远等不到。

    贵的那一半只付一次：读 ``NativeWindowHandle`` 是一次跨进程往返（10~30 µs），
    但一个 UIA 元素的原生句柄在它的生命周期里不会变，所以**读到就记在元素上**，
    之后每次判定只剩一次 ``IsWindow``（本机调用，亚微秒）。因此这条判据可以放在
    **每次属性读**之前而不拖慢热路径 —— 0.8.0 只在「读到空值」时探，结果
    ``is_enabled`` 这种销毁后仍回 `True` 的属性漏了（独立验收第二轮抓到）。

    读不到句柄（替身对象、非窗口元素、provider 拒答、句柄本来就是 0）一律按
    「没证据」算 False —— 判不了的时候不许把「不知道」说成「没了」。
    """
    try:
        hwnd = element._hwnd_cache
    except AttributeError:
        hwnd = None
    if hwnd is None:
        try:
            hwnd = int(live_value(element._raw, PID_NATIVE_WINDOW_HANDLE) or 0)
        except Exception:                     # noqa: BLE001 - 探不动就按「没证据」算
            return False
        try:
            element._hwnd_cache = hwnd        # 记下来：以后只花 IsWindow
        except AttributeError:                # 替身对象没有这个槽位，忽略
            pass
    if not hwnd:
        return False
    return not _is_window(hwnd)


def _not_cached(exc: BaseException) -> bool:
    """provider 报「这项没进缓存」：E_INVALIDARG(0x80070057) / E_FAIL 同源。

    只认这两个码。真·失效（UiaStale）和权限类错误必须继续往上抛 —— 把
    「读不到」一律当成「没缓存、再问一次」，会把真故障藏起来。
    """
    code = getattr(exc, 'hresult', None)
    if code is None:
        args = getattr(exc, 'args', ())
        code = args[0] if args and isinstance(args[0], int) else None
    return code in (-2147024809, -2147467259)


class Element:
    """一个 UIA 元素的句柄。线程绑定：只在持有它的 COM 线程上使用。"""
    __slots__ = ('_runtime', '_raw', '_cache', '_subtree_cached', '_tid', '_patterns',
                 '_was_readable', '_hwnd_cache')

    def __init__(self, runtime: Runtime, raw, *, cached: bool = False) -> None:
        self._runtime = runtime
        self._raw = raw
        self._cache: dict[int, object] | None = {} if cached else None
        # Pattern 对象按 (PatternId, typed, interface) 缓存：GetCurrentPattern 是一次
        # 跨进程往返（约 0.13 ms），而同一个控件重复取同一个 Pattern 是常态
        # （text()、动作、状态读都在反复要）。拿不到也缓存 None，免得每次都去撞
        # 一次失败往返（记事本 Edit 的 TextPattern 就是每次必失败）。
        # 控件能力变化（极罕见）时调 `clear_patterns()`。
        self._patterns: dict | None = None
        # 本元素是否已在**子树级**缓存请求下刷过（见 refresh_subtree_cache）。
        # 只有它为 True 时 children() 才敢走 GetCachedChildren —— 那是一
        # 次本地结构展开，没有跨进程往返。
        self._subtree_cached = False
        # 这个元素**有没有成功读到过属性**。只在出错归因时用：provider 回
        # E_ACCESSDENIED 时，「以前读到过、现在读不动」= 元素没了（窗口关了），
        # 「从来没读到过」= 大概率是真权限问题（UIPI / 受保护进程）。
        # 见 `_looks_dead`。
        self._was_readable = bool(cached)
        # 原生句柄缓存（S1-1 判据）。读一次 ``NativeWindowHandle`` 要一次跨进程往返，
        # 而一个 UIA 元素的原生句柄在它生命周期里不变 —— 所以存下来，之后每次判活
        # 只剩一次本机 ``IsWindow``。``None`` 表示还没读过。
        self._hwnd_cache: int | None = None
        # 创建它的线程。COM 指针只能在同一个 apartment/线程上用；跨线程传
        # Element 靠隐式 marshaling 偶尔能跑通，那是运气不是契约（外部验收
        # S-3）。默认第一次越界用给一条 RuntimeWarning，设
        # ``SPYCORE_STRICT_THREAD=1`` 直接抛 UiaWrongThread。
        self._tid = threading.get_ident()
        self._guard_thread()

    # ---------------------------------------------------------------- 线程

    def _guard_thread(self) -> None:
        """越界使用 Element 时提醒或直接拒绝。每次调用 60 ns 量级，可忽略。"""
        tid = getattr(self, '_tid', None)
        if tid is None:
            return
        cur = threading.get_ident()
        if tid == cur:
            return
        msg = (f'Element 在非创建线程上使用：创建于 {tid}，当前 {cur}。'
               'UIA 元素绑定 COM apartment，跨线程请在本线程重新解析，'
               '或把整个采集放进同一个线程。')
        if _STRICT_THREAD:
            raise UiaWrongThread(msg, op='thread')
        runtime = self._runtime
        if not getattr(runtime, '_thread_warned', False):
            try:
                runtime._thread_warned = True
            except Exception:                 # noqa: BLE001 - 拿不到就每次都提醒
                pass
            warnings.warn(msg, RuntimeWarning, stacklevel=3)

    # ---------------------------------------------------------------- 基础

    @property
    def raw(self):
        """原始 IUIAutomationElement。只有确实需要调 Pattern 时才碰它。"""
        self._guard_thread()
        return self._raw

    @property
    def is_cached(self) -> bool:
        return self._cache is not None

    def prime_subtree(self, *, fields=None) -> list['Element'] | None:
        """一次调用拿到直接子级，且**每个子级自带整棵子树**的缓存。

        这是建树的主性能路径。逐层 ``FindAllBuildCache(Children)`` 是一层一
        次跨进程往返，几千个节点就是几千次，这就是「生成控件数要十几秒」的
        唯一真源；而缓存请求带上 ``TreeScope_Subtree`` 之后，一次调用回来的
        每个子元素都把「自己的整棵子树」一并带在手上了 —— 之后的
        ``GetCachedChildren()`` 全是本地结构展开，零往返。

        ``BuildUpdatedCache`` 看起来更对路，但在 comtypes 下必抛
        ``E_INVALIDARG``（同样的请求走 ``FindAllBuildCache`` 就正常），这条
        路实测走不通，所以这里借一次 Find 来完成「给整棵子树装缓存」。

        返回 ``None`` 表示 provider 不吃子树缓存（资源监视器会直接 E_FAIL），
        调用方照旧逐层枚举 —— 这是优化不是正确性，拿不到就慢着走。

        ``fields``（1.1.0）：只把这些属性装进缓存。整树采集最该传
        ``fields=IDENTITY_FIELD_KEYS``（RuntimeId/名字/类名/类型/矩形四项半）：
        瓶颈是 provider「每节点每项」的往返，少问就线性变快，其余属性照样能
        按需实时读。读缓存里没有的项会现问一次 provider，不会静默回空值。
        """
        self._guard_thread()
        request = (self._runtime.subtree_cache_request if fields is None
                   else self._runtime.subtree_cache_request_for(fields))
        try:
            array = self._raw.FindAllBuildCache(
                SCOPE_CHILDREN, self._runtime.true_condition, request)
        except Exception:                     # noqa: BLE001 - 失败退回慢路
            return None
        children = []
        try:
            count = array.Length
        except Exception:                     # noqa: BLE001 - NULL 数组即无子级
            count = 0
        for i in range(count):
            child = Element(self._runtime, array.GetElement(i), cached=True)
            child._subtree_cached = True
            children.append(child)
        return children

    def _cached_children(self) -> list['Element'] | None:
        """``GetCachedChildren()`` 本地展开；结构没进缓存时返回 None。

        子树缓存刷过（``_subtree_cached``）时，provider 已经把「这个元素有哪
        些子级」一并交回来了，这里不再问它一次。叶子节点上 comtypes 会把
        空数组变成 ValueError，那也是「确实没有子级」而不是失败 —— 只要
        ``_subtree_cached`` 为真就按空处理，不退回慢路（叶子最多，退回去
        等于白做优化）。
        """
        try:
            array = self._raw.GetCachedChildren()
            children = []
            for i in range(array.Length):
                child = Element(self._runtime, array.GetElement(i), cached=True)
                child._subtree_cached = True
                children.append(child)
            return children
        except Exception:                     # noqa: BLE001
            # comtypes 把 NULL 数组（叶子节点）连 ``.Length`` 都不让碰，抛的是
            # ``ValueError: NULL COM pointer access`` —— 和「结构没进缓存」在
            # 这一层长得一模一样。区分靠 ``_subtree_cached``：刷过子树缓存就
            # 说明结构在手里，抛错只能是叶子。
            return [] if self._subtree_cached else None

    def _translate(self, exc: Exception, op: str, detail: str = '') -> UiaError:
        """统一翻译，外加一条「E_ACCESSDENIED 到底算权限还是算失效」的判定。

        关窗/杀进程后，provider 对属性读回的是 ``E_ACCESSDENIED (0x80070005)``，
        跟真 UIPI 拦截同一个 HRESULT。只看 HRESULT 会把「元素没了」报成
        「权限不足」，调用方按 ``UiaStale`` 分支去重定位就永远收不到信号
        （外部验收 S-1）。这里做一次反向探测：拿同一个元素再读一次 ProcessId，
        读得到说明元素还活着（那是真权限问题），读不到说明已经不可达（判定失效）。

        代价只在出错路径上多一次跨进程读；正常读取完全不受影响。
        """
        err = classify(exc, op=op, detail=detail)
        if isinstance(err, UiaAccessDenied) and self._looks_dead():
            note = f'{detail} ' if detail else ''
            return UiaStale(note + '元素已不可达（provider 回 E_ACCESSDENIED，二次探测同样失败）',
                            hresult=err.hresult, op=op)
        return err

    def _hwnd_gone(self) -> bool:
        """元素对应的原生 HWND 已被销毁、而进程还在？（外部验收 S1-1）

        判定本体在模块级 :func:`hwnd_gone`（``wait`` 那边也用同一条，走模块函数比
        ``getattr(元素, '_hwnd_gone')`` 那种字符串访问干净——字符串绕过静态检查，
        死属性门禁判红是对的）。
        """
        return hwnd_gone(self)

    def _looks_dead(self) -> bool:
        """``E_ACCESSDENIED`` 之后的反向探测：元素「没了」还是「真没权限」。

        两条证据，从便宜到贵：

        1. **缓存里已经有 ProcessId**（子树缓存必然带）→ 直接问系统这个进程还在不在，
           零跨进程调用。进程没了 = 失效；进程在 = 权限问题。
        2. 没有缓存 pid → 现问一次 ``ProcessId``：回一个号码说明元素还活着（权限问题）；
           回「元素不可用」一类错误说明失效；回**同一个 E_ACCESSDENIED** 说明判不了 ——
           按**权限**处理。

        第 2 条的第 3 种情形是 0.2.28 收紧的：以前「二次探测也失败就判死」会把真正的
        UIPI / 受保护进程一律报成 :class:`UiaStale`，调用方按失效分支重试就会一直打转，
        永远看不到「权限不足」这个真因。现在只把「有明确失效证据」判死。
        """
        pid = None
        cache = self._cache
        if cache is not None:
            pid = cache.get(PROPERTY_IDS['process_id'])
        if pid:
            return not _process_alive(int(pid))
        try:
            self._raw.GetCurrentPropertyValue(PROPERTY_IDS['process_id'])
            return False
        except Exception as exc:              # noqa: BLE001
            if isinstance(classify(exc), UiaAccessDenied):
                # 同一个 E_ACCESSDENIED，分不出「刚关窗」和「受保护进程」。
                # 用历史证据收口：这个元素**以前读到过**，现在连探针都读不动 ——
                # 那就是没了（窗口关了/进程退了）；从来没读到过 —— 按权限报。
                return bool(getattr(self, '_was_readable', False))
            return True

    def _get(self, pid: int):
        if self._cache is not None:
            if pid not in self._cache:
                try:
                    self._cache[pid] = normalize(pid, self._raw.GetCachedPropertyValue(pid))
                except Exception as exc:      # noqa: BLE001 - 统一翻译后再抛
                    if is_null_pointer(exc):  # provider 没给这项值，按空值记
                        self._cache[pid] = default_for(pid)
                    elif _not_cached(exc):
                        # 子树缓存只装树上要用的那几项（TREE_PROPERTY_IDS），
                        # 清单外的属性（help_text、accelerator_key…）没有缓存
                        # 条目，provider 会回 E_INVALIDARG。这些值照样要能读，
                        # 只是得现问一次；结果记进字典，第二次不再往返。
                        self._cache[pid] = self._read_live(pid)
                    else:
                        raise self._translate(exc, 'get_cached', detail=f'pid={pid}') from exc
            self._was_readable = True
            return self._cache[pid]
        return self._read_live(pid)

    def _read_live(self, pid: int):
        """绕开缓存现问一次 provider。缓存未命中的那几项走这里。"""
        self._guard_thread()
        attempts = INVALID_ARG_ATTEMPTS
        while True:
            attempts -= 1
            try:
                value = normalize(pid, live_value(self._raw, pid))
                break
            except Exception as exc:          # noqa: BLE001
                if is_null_pointer(exc):
                    return default_for(pid)
                if attempts > 0 and is_invalid_arg(exc):
                    # E_INVALIDARG 有两种：真不支持（重试也没用）和并发竞态
                    # （多线程同时问桌面根 provider 时的瞬时错，紧接着再要就成功）。
                    # 这里只做**有界**重试，仍然失败就照原样翻译往外抛，
                    # 绝不把「真不支持」改写成正常值（WorkBuddy 独立测试 H02）。
                    continue
                detail = f'pid={pid}'
                if is_invalid_arg(exc):
                    # 重试三次仍是 E_INVALIDARG 的两种真原因，写进消息里比留一个
                    # 裸 HRESULT 有用：要么这项属性 provider 不支持，要么这条
                    # **新建的 STA 线程**当场读不动桌面 provider（窗口站/套间状态），
                    # 后者换线程（用长驻线程重试）才有效，在本线程重读多少次都一样。
                    detail += '（属性不支持，或新建线程首读桌面 provider 的瞬时故障；换长驻线程重试）'
                raise self._translate(exc, 'get_live', detail=detail) from exc
        # 每次属性读之前先问一句「它的原生句柄还在吗」。
        # 为什么不是「读到空值才问」（0.8.0 的做法）：Win32 对已销毁的 HWND 回的默认值
        # 分两类，空名字/全零矩形能被「空值」判据抓住，而 ``is_enabled=True`` 这种
        # **不空的默认值**抓不住 —— 独立验收第二轮就是这么漏的。也不是「以前读通过才问」：
        # 那样「拿到元素先销毁、再读第一次」仍然静默（同轮 S3-1）。所以这里无条件问。
        # 代价可控：读句柄那一次跨进程往返每个元素只付一次（缓存在 ``_hwnd_cache``），
        # 之后每次判定就是一次本机 ``IsWindow``（约 0.1 µs）；非窗口元素句柄为 0，
        # 缓存后直接返回「没证据」，不再重读。
        if self._hwnd_gone():
            raise UiaStale('元素已不可达（原生窗口/控件已销毁，进程仍在）', op='get_live')
        return value

    # ---------------------------------------------------------------- 属性

    @property
    def name(self) -> str:
        return self._get(PROPERTY_IDS['name'])

    @property
    def class_name(self) -> str:
        return self._get(PROPERTY_IDS['class_name'])

    @property
    def automation_id(self) -> str:
        return self._get(PROPERTY_IDS['automation_id'])

    @property
    def control_type(self) -> int:
        return self._get(PROPERTY_IDS['control_type'])

    @property
    def control_type_name(self) -> str:
        return control_type_name(self.control_type)

    @property
    def legacy_type_name(self) -> str:
        """老库拼法 ``XxxControl``，只给「要写进文本」的地方用。

        定位符、快照列、复核判定用的都是这个拼法；转换只在这里发生，
        调用方不要自己拼 ``+ 'Control'``。
        """
        return control_type_legacy_name(self.control_type)

    @property
    def localized_control_type(self) -> str:
        return self._get(PROPERTY_IDS['localized_control_type'])

    @property
    def rect(self) -> tuple[int, int, int, int] | None:
        """屏幕坐标 ``(left, top, right, bottom)``，**物理像素**。

        UIA 会按「调用线程的 DPI 感知级别」虚拟化坐标：不感知的进程在 125%
        缩放下读到的是逻辑矩形（1.25 倍偏小），而 ``SetCursorPos`` 收物理像素。
        这里读属性时临时钉 per-monitor DPI，保证读到的矩形和点下去的像素在
        同一个空间。100% 缩放下行为不变。

        **为什么不是一行 ``with physical_coords(): return self._get(...)``**
        （0.2.31）：``rect`` 是最热的访问器（每次画覆盖框、每次点击取中心都读），
        而同进程交替 A/B 显示上面这一行让 ``rect`` 比老包慢 10~13%——差额不在
        UIA 调用，在两段纯 Python：通用 ``live_value`` + ``normalize`` 的
        VARIANT 往返，以及每次都现造一个上下文管理器。改成：无子树缓存时直接用
        类型化的 ``CurrentBoundingRectangle``（provider 少一次 VARIANT 包装），
        线程已感知就跳过钉上下文。子树缓存命中时仍走 ``_get``，语义不变。
        """
        cache = self._cache
        if cache is not None:
            value = cache.get(PID_RECT, _MISSING)
            if value is not _MISSING:
                return value
            return self._get(PID_RECT)          # 缓存里没有：让原逻辑去问或补
        self._guard_thread()
        try:
            if _at_target_context():
                box = self._raw.CurrentBoundingRectangle
            else:
                with physical_coords():
                    box = self._raw.CurrentBoundingRectangle
        except Exception as exc:                # noqa: BLE001
            if is_null_pointer(exc):
                return default_for(PID_RECT)
            raise self._translate(exc, 'get_live', detail='rect') from exc
        self._was_readable = True
        value = (int(box.left), int(box.top), int(box.right), int(box.bottom))
        # 同 ``_read_live``：读之前先探一句句柄在不在（无条件，见那边的理由）。
        # 这里比属性那条更值得：抓图、点击、覆盖率框全都靠 rect，读到一个全零矩形
        # 比抛异常危险得多（而且全零矩形不一定是失效，界面上真有尺寸为零的控件）。
        if self._hwnd_gone():
            raise UiaStale('元素已不可达（原生窗口/控件已销毁，进程仍在）', op='rect')
        return value

    @property
    def runtime_id(self) -> tuple[int, ...]:
        return self._get(PROPERTY_IDS['runtime_id'])

    @property
    def process_id(self) -> int:
        return self._get(PROPERTY_IDS['process_id'])

    @property
    def framework_id(self) -> str:
        return self._get(PROPERTY_IDS['framework_id'])

    @property
    def is_enabled(self) -> bool:
        return self._get(PROPERTY_IDS['is_enabled'])

    @property
    def is_offscreen(self) -> bool:
        return self._get(PROPERTY_IDS['is_offscreen'])

    @property
    def has_focus(self) -> bool:
        return self._get(PROPERTY_IDS['has_focus'])

    @property
    def is_keyboard_focusable(self) -> bool:
        return self._get(PROPERTY_IDS['is_keyboard_focusable'])

    @property
    def help_text(self) -> str:
        return self._get(PROPERTY_IDS['help_text'])

    @property
    def accelerator_key(self) -> str:
        return self._get(PROPERTY_IDS['accelerator_key'])

    @property
    def access_key(self) -> str:
        return self._get(PROPERTY_IDS['access_key'])

    @property
    def is_control_element(self) -> bool:
        """是否算控件视图里的一个控件；读不到时按 True（宁可多算一个候选）。"""
        try:
            return bool(live_value(self._raw, PID_IS_CONTROL_ELEMENT))
        except Exception as exc:              # noqa: BLE001
            if is_null_pointer(exc):
                return True
            raise self._translate(exc, 'get_live', detail='is_control_element') from exc

    @property
    def native_window_handle(self) -> int:
        """HWND；不进缓存请求，始终现取一次（0 表示不是窗口级元素）。"""
        try:
            return int(live_value(self._raw, PID_NATIVE_WINDOW_HANDLE) or 0)
        except Exception as exc:              # noqa: BLE001
            if is_null_pointer(exc):
                return 0
            raise self._translate(exc, 'get_live', detail='hwnd') from exc

    # ------------------------------------------------ 额外属性（不进缓存请求）

    def _extra(self, key: str, cast=None, empty=None):
        """现取一次「不在 16 项冻结清单里」的属性。

        为什么不进缓存请求：那 16 项是缓存请求、基准和测试的共同前提，改它要评审；
        而且实测多加一项缓存属性会让整树请求按节点数线性变贵（``localized_control_type``
        在 5400 节点上单项 +1295 ms）。这 11 项平时用不到，按需现取一次
        （单项约 0.1~0.3 ms）才是对的口径。

        读不到就返回 ``empty``（默认 ``None``）：NULL 指针是「这一项没有值」，
        不是「读失败」，别让一次探测挂掉整段逻辑。其它异常照常翻译上抛。
        """
        pid = EXTRA_PROPERTY_IDS[key]
        self._guard_thread()
        try:
            value = live_value(self._raw, pid)
        except Exception as exc:              # noqa: BLE001
            if is_null_pointer(exc):
                return empty
            raise self._translate(exc, 'get_live', detail=key) from exc
        if value is None:
            return empty
        return cast(value) if cast is not None else value

    @property
    def is_password(self) -> bool:
        """是不是密码框（``IsPassword``）。**自动化第一步就该问这个**：
        否则读出来的值会被原样写进日志/报告。读不到按 False。
        """
        return bool(self._extra('IsPassword', empty=False))

    @property
    def is_content_element(self) -> bool:
        """是否属于内容视图（``IsContentElement``）；读不到按 False。"""
        return bool(self._extra('IsContentElement', empty=False))

    @property
    def is_data_valid_for_form(self) -> bool:
        """表单值当前是否合法（``IsDataValidForForm``）。

        ``False`` 就是 provider 明确说「输入不合法」—— 校验场景直接问它，
        别去正则猜文案。读不到按 True（不冤判）。
        """
        return bool(self._extra('IsDataValidForForm', empty=True))

    @property
    def is_required_for_form(self) -> bool:
        """是否必填项（``IsRequiredForForm``）；读不到按 False。"""
        return bool(self._extra('IsRequiredForForm', empty=False))

    @property
    def item_status(self) -> str:
        """项状态文本（``ItemStatus``），例如「正在下载」「未读」；没有则为空串。"""
        return self._extra('ItemStatus', str, '')

    @property
    def item_type(self) -> str:
        """项类型文本（``ItemType``），例如「文档」「文件夹」；没有则为空串。"""
        return self._extra('ItemType', str, '')

    @property
    def orientation(self) -> int:
        """排列方向（``Orientation``）：0 不确定 / 1 横 / 2 竖；读不到为 0。

        用数字不用字符串：与 ``control_type`` 一套口径（都是 UIA 枚举 id），
        免得再维护一份「横/竖」的词表。
        """
        return self._extra('Orientation', int, 0)

    @property
    def culture(self) -> int:
        """区域文化 LCID（``Culture``），例如 2052 = zh-CN；读不到为 0。

        看控件被 provider 报成哪个语言，排查「中文界面读到英文类型名」时用。
        """
        return self._extra('Culture', int, 0)

    @property
    def provider_description(self) -> str:
        """provider 自述（``ProviderDescription``），例如 ``Microsoft: MSAA Proxy``。

        排查「这控件谁画的、走的哪个代理」时唯一可信的一项 —— 比按
        FrameworkId 猜 UIA/Win32/MSAA 准。
        """
        return self._extra('ProviderDescription', str, '')

    @property
    def aria_role(self) -> str:
        """ARIA role（``AriaRole``），Chromium/Gecko 系控件才有；没有则为空串。"""
        return self._extra('AriaRole', str, '')

    @property
    def aria_properties(self) -> str:
        """ARIA properties 原文（``AriaProperties``）；没有则为空串。"""
        return self._extra('AriaProperties', str, '')

    # ---------------------------------------------------------------- 判等 / 命中点

    def same(self, other: 'Element | None') -> bool:
        """两个元素是不是同一个 UIA 元素（老库 ``ControlsAreSame``）。

        交给 ``CompareElements`` 而不是比 ``runtime_id``：跨进程回来的两份代理量，
        RuntimeId 相等不等于同一元素（元素被重建过就是另一个了），比下去会把
        「换了身的同一位置」误判成命中。``other=None`` 一律 False。

        别拿它当 ``refind()`` 用：它只回答「这两份引用是不是同一个」，不重新搜索。
        任一方已失效时抛 ``UiaStale``（不是返回 ``False``）：返回 ``False`` 会让
        调用方以为「元素换了」，实际是「元素没了」，两种处置完全不同。
        """
        if other is None:
            return False
        self._guard_thread()
        # 先探活性再看比较结果：``CompareElements`` 对同一个已销毁的元素**会回 True**，
        # 于是 ``el.same(el)`` 在一份死引用上给的是一个看着很健康的 True ——
        # 独立验收第二轮把这条也抓出来了。判等的前提是两边都还活着。
        if self._hwnd_gone() or hwnd_gone(other):
            raise UiaStale('元素已不可达（原生窗口/控件已销毁，进程仍在）', op='compare_elements')
        try:
            result = bool(self._runtime.compare_elements(self._raw, other.raw))
        except Exception as exc:              # noqa: BLE001
            raise self._translate(exc, 'compare_elements') from exc
        if not result and (self._hwnd_gone() or hwnd_gone(other)):
            # CompareElements 对「已经销毁的 HWND」照常回 False，看着像「换了身」，
            # 实际是「没了」。这两种处置完全不同（一个是重定位，一个是重建），
            # 所以这里按契约抛 UiaStale，不交 False。
            raise UiaStale('元素已不可达（原生窗口/控件已销毁，进程仍在）', op='compare_elements')
        return result

    def clickable_point(self) -> tuple[int, int] | None:
        """provider 认可的一个「可点中的点」；不给点返回 None（老库 ``GetClickablePoint``）。

        和 ``rect`` 的区别：虚拟化列表项、离屏元素、被遮挡的部分，``rect`` 可能给出
        空矩形或落在别的控件上，而 provider 仍能指出一个真正命中自己的点。
        拿不到点（provider 不支持）返回 None，由调用方退回 ``rect`` 中心。

        这是**询问型探针，不抛「元素不可用」**：窗口元素、刚被销毁的控件、
        没有可点区域的容器，provider 一律回 ``UIA_E_ELEMENTNOTAVAILABLE``
        (``0x80040201``，本机真机实测资源监视器窗口就是这条)——那正是
        「拿不到点」，按契约返回 ``None``。真接不住的情况（跨套间、
        参数错误）仍然抛翻译后的 ``UiaError``。
        """
        with physical_coords():
            try:
                got = self._raw.GetClickablePoint()
            except Exception as exc:              # noqa: BLE001
                if is_null_pointer(exc) or is_no_clickable_point(exc):
                    return None
                raise self._translate(exc, 'get_live', detail='clickable_point') from exc
        # comtypes 的返回形状见过两种：(POINT, VARIANT_BOOL) 与裸 POINT
        bare_point = False
        if isinstance(got, tuple) and len(got) == 2 and hasattr(got[0], 'x'):
            point, ok = got
            if not int(ok):
                return None
            got = point
        else:
            bare_point = True
        if not hasattr(got, 'x'):
            return None
        x, y = int(got.x), int(got.y)
        if bare_point and (x, y) == (0, 0):
            # 裸 POINT 没有 ok 位，分不清「真的是 (0,0)」还是「comtypes 把失败摊成零值」。
            # 本层契约是「拿不到就 None、绝不编 (0,0)」（第三方复核 2026-12-26 建议-③），
            # 所以这一格按「拿不到」处理。座标 (0,0) 是屏幕左上角，现实中不可能是
            # 某个控件的可点中心；调用方若要硬点这个角落，直接用 input.click(0, 0)。
            return None
        return x, y

    # ---------------------------------------------------------------- 父链

    def parent(self) -> 'Element | None':
        """父元素（**原始视图**走法）。桌面根没有父，返回 None。

        必须和 :meth:`raw_children` 同一个视图：控件视图会吞掉中间那层壳，
        于是「祖先链」与「按 raw 建的树」层级对不上 —— 捕获时链认不到目标就
        退回逐节点 live 重扫（实测 3.4s → 6s），复核时按树生成的 Depth 也
        必然报「层级没对上」。

        父链上溯每层一次跨进程调用，不比读属性便宜，别在循环里反复走。
        """
        try:
            raw = self._runtime.raw_walker.GetParentElement(self._raw)
        except Exception as exc:              # noqa: BLE001
            if is_null_pointer(exc):
                return None
            raise self._translate(exc, 'get_parent') from exc
        raw = _alive(raw)
        return None if raw is None else Element(self._runtime, raw)

    # ---------------------------------------------------------------- 查找

    @staticmethod
    def _type_id_of(value) -> int:
        """``control_type`` 条件值归一成整数 id；解析不出来就抛，绝不下沉成 0。

        为什么必须在这里拦：``property_condition(PID, 0)`` 会让 provider 直接回
        ``E_INVALIDARG``（comtypes 里看到的是裸 ``COMError(-2147024809, '参数错误')``），
        调用方拿到的是一条跟「控件类型写错了」毫无关系的报错。传字符串
        ``'NoSuchType'`` 以前就是这样炸的（WB 第六轮复核实测）。
        """
        if isinstance(value, bool):
            raise UiaError('control_type 不接受布尔值', op='condition')
        if isinstance(value, int):
            return value
        text = str(value).strip()
        if text.isdigit():
            return int(text)
        type_id = control_type_id(text)
        if not type_id:
            raise UiaError(f'未知控件类型 {value!r}', op='condition')
        return type_id

    def _condition(self, *, name=None, class_name=None, automation_id=None, control_type=None):
        self._guard_thread()
        rt = self._runtime
        build = []
        if name is not None:
            build.append(rt.property_condition(PROPERTY_IDS['name'], name))
        if class_name is not None:
            build.append(rt.property_condition(PROPERTY_IDS['class_name'], class_name))
        if automation_id is not None:
            build.append(rt.property_condition(PROPERTY_IDS['automation_id'], automation_id))
        if control_type is not None:
            build.append(rt.property_condition(PROPERTY_IDS['control_type'],
                                               self._type_id_of(control_type)))
        return rt.and_condition(*build) if build else rt.true_condition

    def find_all(self, *, scope: int = SCOPE_DESCENDANTS, cached: bool = True,
                 depth: 'int | None' = None, fields=None, **kwargs) -> list['Element']:
        """按属性条件批量查找。``cached=True`` 时一次带回 16 个属性。

        provider 可能**整类拒绝**带缓存请求的 Find（实测资源监视器对
        ``Descendants + subtree cache`` 直接回 ``E_FAIL 0x80004005``）。这时
        退回不带缓存的 ``FindAll``，元素按实时模式返回，并给一条
        ``RuntimeWarning``（每 runtime 一次）——降级要能被看见，不能装成正常。

        provider 有时不回空数组，而是回**NULL**——资源监视器的 Descendants
        实测就是这样：同一条件隔一会儿再问，给回几千上万条。NULL **不等于**
        「没命中」，所以带短退避重试；几次都是 NULL 才抛 :class:`UiaError`。
        「真的没命中」provider 回的是**有效空数组**（``Length=0``），这时只问
        一次、不重试、不睡，正常返回 ``[]``。

        NULL 的三种形态都算一次尝试：① 回值为 NULL 的数组指针；② 调用时抛
        ``ValueError('NULL COM pointer access')``；③ 数组「truthy 但坏掉」——
        读 ``Length`` 或 ``GetElement`` 时才抛 NULL。第三次仍是 NULL 时抛的
        :class:`UiaError` 会带上最后一次原始异常（``__cause__``），便于分辨
        provider 到底是不给结果还是报错。

        与 :meth:`find_first` 的不对称是**故意的**：``FindFirst`` 未命中在
        WinForms 上本来就回 NULL，无法与「瞬时 NULL」区分，重试会让所有正常
        的「没找到」多问两趟，所以 ``find_first`` 的 ``None`` 同时表示这两种
        情况（见 README「find_first 的 None」一节）。

        ``depth``（0.2.20 新增）：只认到第几层，``1`` 就是直接子级。

        - ``depth=1`` 直接换成 ``scope=Children`` 走 provider 原生范围，**不需要裁剪**，
          比 Descendants 再筛便宜得多（大树上尤其明显）。
        - ``depth>=2`` 仍发 Descendants，再按**父链**裁剪：每个命中项向上走至多
          ``depth`` 层，走到本元素才算数。代价是「每命中一项、每层一次跨进程调用」，
          命中面很大时（成百上千）不要拿它当过滤网，改用更紧的 ``control_type``。
        - 传了 ``depth`` 就以它为准，忽略 ``scope``。
        - 祖先链用 ``parent()``（原始视图），与建树同一视图，不会错层。

        ``fields``（1.1.0）：``cached=True`` 时只把这些属性装进缓存（见
        :meth:`prime_subtree`）。命中面很大、随后又只用到身份四项时传
        ``fields=IDENTITY_FIELD_KEYS``，省的是 provider 每节点每项的往返。
        """
        if depth is not None:
            if isinstance(depth, bool) or not isinstance(depth, int) or depth < 1:
                raise ValueError(f'depth 至少是 1（1 = 只看直接子级），收到 {depth!r}')
            if depth == 1:
                scope = SCOPE_CHILDREN          # 原生范围，provider 只管一层，无需裁剪
                depth = None
        cond = self._condition(**kwargs)
        request = None

        def _request():
            # 只在 cached=True 时才会被调用：非缓存查找不问缓存请求，
            # 否则「refresh 一次」也要白拿一份缓存（还会碰 runtime 的懒加载）。
            nonlocal request
            if request is None:
                request = (self._runtime.cache_request if fields is None
                           else self._runtime.cache_request_for(fields))
            return request

        op = 'find_all_cached' if cached else 'find_all'
        last_exc = None
        for attempt in range(_NULL_ARRAY_TRIES):
            try:
                raw_found = (self._raw.FindAllBuildCache(scope, cond, _request())
                             if cached else self._raw.FindAll(scope, cond))
                found = _alive(raw_found)
                if found is not None:
                    # 结果消费段也在保护内：合成出来的「truthy 坏数组」会在读
                    # Length/取元素时才抛 NULL，漏出去就是裸 ValueError。
                    hits = [Element(self._runtime, found.GetElement(i), cached=cached)
                            for i in range(found.Length)]
                    if depth is not None and depth > 1:
                        hits = [el for el in hits if self._within_depth(el, depth)]
                    return hits
            except Exception as exc:          # noqa: BLE001
                # NULL 有两种形态：① 回一个值为 NULL 的数组指针（上面 _alive 归一）；
                # ② comtypes 在访问时抛 ``ValueError: NULL COM pointer access``。
                # 两种都是「provider 没给结果」，都算一次 NULL 尝试——把它当空列表
                # 返回就是同一类假绿（第三方复核 2026-12-26 的建议-1）。
                if is_null_pointer(exc):
                    last_exc = exc
                elif cached and _not_cached(exc):
                    self._warn_cache_rejected('find_all', exc)
                    return self.find_all(scope=scope, cached=False, **kwargs)
                else:
                    raise self._translate(exc, op) from exc
            else:
                last_exc = None                # 走到这里说明是 NULL 数组（found is None）
            if attempt + 1 < _NULL_ARRAY_TRIES:
                time.sleep(_NULL_ARRAY_BACKOFF * (attempt + 1))
        reason = '抛 NULL COM pointer access' if last_exc is not None else '回 NULL 数组'
        raise UiaError(f'provider 连 {_NULL_ARRAY_TRIES} 次都只{reason}（不是空结果）',
                       op=op) from last_exc

    def _within_depth(self, el: 'Element', depth: int) -> bool:
        """``el`` 是不是本元素 ``depth`` 层以内的后代（父链上溯判定）。

        每层一次跨进程 ``GetParentElement``，命中面大时别拿它当过滤网。
        ``same()`` 抛 :class:`UiaStale`（元素在中途没了）按「不在范围内」处理：
        它已经不算本次结果，不该让整个查找失败。
        """
        cur = el
        for _ in range(depth):
            cur = cur.parent()
            if cur is None:
                return False
            try:
                if cur.same(self):
                    return True
            except UiaError:
                return False
        return False

    def _warn_cache_rejected(self, op: str, exc: BaseException) -> None:
        """缓存请求被 provider 拒绝：退化成实时读，但要留一条可查的痕迹。"""
        runtime = self._runtime
        if getattr(runtime, '_cache_warned', False):
            return
        try:
            runtime._cache_warned = True
        except Exception:                     # noqa: BLE001 - 拿不到就每次提醒
            pass
        code = getattr(exc, 'hresult', None)
        warnings.warn(f'{op}: provider 拒绝了缓存请求（hresult={code}），'
                      '本次降级为实时读，元素不带缓存；要固定走实时请显式传 cached=False。',
                      RuntimeWarning, stacklevel=4)

    def find_first(self, *, scope: int = SCOPE_DESCENDANTS, cached: bool = False,
                   depth: 'int | None' = None, **kwargs) -> 'Element | None':
        """查第一个命中项。默认走实时路径，因为只要一个元素时缓存是纯亏。

        ``depth``（0.2.20 新增）：``1`` 等于只看直接子级，直接换成 ``scope=Children``
        的原生 ``FindFirst``，不裁剪、不额外往返；``>=2`` 用 ``find_all(depth=...)``
        取第一个（会先把该层的命中项都取回来再裁，命中面大时慎用）。
        """
        if depth is not None:
            if isinstance(depth, bool) or not isinstance(depth, int) or depth < 1:
                raise ValueError(f'depth 至少是 1（1 = 只看直接子级），收到 {depth!r}')
            if depth == 1:
                scope = SCOPE_CHILDREN
            else:
                # 逐个判层、命中第一个就返回：不要把整批都裁一遍再取首项
                # （400 个命中就是 400 次父链往返，白等）。
                for el in self.find_all(scope=SCOPE_DESCENDANTS, cached=cached, **kwargs):
                    if self._within_depth(el, depth):
                        return el
                return None
            depth = None
        cond = self._condition(**kwargs)
        op = 'find_first_cached' if cached else 'find_first'
        try:
            found = (self._raw.FindFirstBuildCache(scope, cond, self._runtime.cache_request)
                     if cached else self._raw.FindFirst(scope, cond))
        except Exception as exc:              # noqa: BLE001
            if is_null_pointer(exc):          # WinForms 上没命中就走这条路
                return None
            if cached and _not_cached(exc):
                self._warn_cache_rejected('find_first', exc)
                return self.find_first(scope=scope, cached=False, **kwargs)
            raise self._translate(exc, op) from exc
        raw = _alive(found)
        if raw is None:
            return None
        element = Element(self._runtime, raw, cached=cached)
        if cached:
            # 用**手里已有的**缓存属性复核一次，零额外往返。provider 理论上按精确
            # 条件给元素，但实测有宿主把 Name 条件的边角（前后空格、隐藏字符）处理
            # 得不一样；把不匹配的元素交出去，上层就会去点错控件——比「没找到」
            # 危险得多。所以复核不过一律当没找到，并留一条可查的痕迹。
            verdict = element._cached_match(**kwargs)
            if verdict is False:
                self._warn_local_mismatch(kwargs)
                return None
        return element

    def _cached_match(self, *, name=None, class_name=None, automation_id=None,
                      control_type=None) -> bool | None:
        """用已有缓存属性复核命中条件，**不发任何跨进程调用**。

        返回 ``True`` 匹配、``False`` 明确不匹配、``None`` 无法免费判断
        （元素没带缓存，或条件项不在缓存里 —— 例如 ``find_first(cached=False)``）。
        """
        cache = self._cache
        if cache is None:
            return None
        checks = []
        if name is not None:
            checks.append((PROPERTY_IDS['name'], name))
        if class_name is not None:
            checks.append((PROPERTY_IDS['class_name'], class_name))
        if automation_id is not None:
            checks.append((PROPERTY_IDS['automation_id'], automation_id))
        if control_type is not None:
            checks.append((PROPERTY_IDS['control_type'], self._type_id_of(control_type)))
        for pid, want in checks:
            if pid not in cache:
                return None                    # 这项没缓存，判不了，不猜
            if cache[pid] != want:
                return False
        return True

    def _warn_local_mismatch(self, kwargs) -> None:
        """provider 回的元素的缓存属性与条件不符：只提醒一次，避免刷屏。"""
        runtime = self._runtime
        if getattr(runtime, '_mismatch_warned', False):
            return
        try:
            runtime._mismatch_warned = True
        except Exception:                     # noqa: BLE001 - 拿不到就每次提醒
            pass
        wanted = ', '.join(f'{k}={v!r}' for k, v in kwargs.items() if v is not None)
        warnings.warn(f'find_first: provider 返回的元素与条件不符（{wanted}），'
                      '已按「没找到」处理（本地复核不通过的元素不当命中用）。',
                      RuntimeWarning, stacklevel=4)

    def pattern(self, pattern_id: int | str, interface=None, *, typed: bool = True):
        """取一个 Pattern，拿不到就返回 None。

        ``pattern_id`` 收 int（``PatternId``）也收名字（``'Invoke'``、``'Text'``）；
        名字拼错抛 :class:`UiaError` 并列出可用名（不把 str 直接丢给 comtypes）。

        ``GetCurrentPattern`` 对不支持的 Pattern 会抛 NULL 指针（实测 EMC 的 TabItem
        就是这样），这不是错误，是能力边界。需要强类型时传 ``interface``。

        ``typed=True``（默认）时，对已知 Pattern 自动 ``QueryInterface`` 到强类型接口：
        ``GetCurrentPattern`` 原本交回的是 ``POINTER(IUnknown)``，不 QI 就读
        ``.Invoke`` / ``.CurrentCanMaximize`` 会抛 ``AttributeError``。拿不到强类型
        （provider 只给裸接口）时退回裸接口，不因此报错。

        结果按 ``(PatternId, typed, interface)`` 记在本元素上：同一个控件反复要同一个
        Pattern 是常态（``text()``、动作、状态读都这样），而每次 ``GetCurrentPattern``
        都是一次跨进程往返（~0.13 ms）。「不支持」也缓存（存 ``None``），免得每次都去
        撞一次注定失败的往返。控件真的换了能力时调 :meth:`clear_patterns`。
        """
        self._guard_thread()
        if isinstance(pattern_id, str):
            # 名字也收：手写 'Invoke' 是自然的写法，但 comtypes 的
            # GetCurrentPattern 只认 int —— 直接把 str 丢进去，调用方看到的
            # 是一句 "argument 1: TypeError: 'str' object cannot be interpreted
            # as an integer"，跟「名字对不对」毫无关系（2026-12-27 实测踩到）。
            name = pattern_id
            pattern_id = pattern_id_of(name)
            if not pattern_id:
                raise UiaError(f'未知 Pattern 名 {name!r}（可用 '
                               f'{"、".join(PATTERN_IDS)}）', op='get_pattern')
        cache = getattr(self, '_patterns', None)
        key = (pattern_id, typed, interface)
        if cache is not None:
            try:
                return cache[key]
            except KeyError:
                pass
        result = self._get_pattern(pattern_id, interface, typed)
        if cache is None:
            cache = self._patterns = {}
        cache[key] = result
        return result

    def clear_patterns(self) -> None:
        """丢掉本元素缓存下来的 Pattern（控件换了能力时用；平常不必调）。"""
        self._patterns = None

    def _get_pattern(self, pattern_id: int, interface, typed: bool):
        """``pattern()`` 的未缓存实现。"""
        try:
            raw = self._raw.GetCurrentPattern(pattern_id)
        except Exception as exc:              # noqa: BLE001
            if is_null_pointer(exc):
                return None
            raise self._translate(exc, 'get_pattern', detail=f'id={pattern_id}') from exc
        # 不支持该 Pattern 的 provider 有两种「没有」：抛 NULL 指针异常，或者
        # 干脆交回一个**值为 NULL 的指针对象**（记事本的 Edit 对 TextPattern
        # 就是这样）。后者不归一成 None，后面读 .DocumentRange 就变成一行
        # 看不懂的 AttributeError: 'POINTER(IUnknown)' has no attribute ...
        raw = _alive(raw)
        if raw is None:
            return None
        if interface is None and typed:
            interface = self._interface_for(pattern_id)
        if interface is None:
            return raw
        try:
            return raw.QueryInterface(interface)
        except Exception:                     # noqa: BLE001  只给裸接口的 provider
            return raw

    def _interface_for(self, pattern_id: int):
        """按 PatternId 到类型库里查强类型接口；查不到返回 None。"""
        name = interface_name(pattern_id)
        if not name:
            return None
        try:
            module = self._runtime.module
        except Exception:                     # noqa: BLE001  未绑定时不做强类型
            return None
        return getattr(module, name, None)

    def children(self, *, cached: bool = False) -> list['Element']:
        """直接子元素（控件视图）。

        三条路，按代价从低到高选：

        1. 子树缓存已就位 → ``GetCachedChildren()``，本地零往返，建树主路径；
        2. 默认（``cached=False``）→ 控件视图 walker 兄弟走，与老包
           ``GetChildren()`` 同一策略：``N+1`` 次轻调用。实测 3 个子级
           3.2 ms，``FindAll`` 那条路 4.5 ms；
        3. ``cached=True`` 且没有子树缓存 → ``FindAllBuildCache``：一次调用
           就把每个子级的属性一起带回来。只有「子级成百上千、且随后要逐个
           读属性」时它才划算（一次性把属性算完），小规模纯亏 1.3 ms。

        要批量取属性请走 :meth:`prime_subtree` / ``descendants(cached=True)``，
        不要靠这里碰运气。
        """
        if self._subtree_cached:
            got = self._cached_children()
            if got is not None:
                return got
            return self._walk_children()
        if cached:
            return self.find_all(scope=SCOPE_CHILDREN, cached=True)
        return self._walk_children()

    def _walk_children(self) -> list['Element']:
        """控件视图 walker 逐个走兄弟。与 :meth:`raw_children` 对称，只换遍历器。"""
        self._guard_thread()
        try:
            raw = self._runtime.walker.GetFirstChildElement(self._raw)
        except Exception as exc:              # noqa: BLE001
            if is_null_pointer(exc):
                return []
            raise self._translate(exc, 'get_children') from exc
        out = []
        while True:
            raw = _alive(raw)
            if raw is None:
                return out
            out.append(Element(self._runtime, raw))
            try:
                raw = self._runtime.walker.GetNextSiblingElement(raw)
            except Exception as exc:          # noqa: BLE001
                if is_null_pointer(exc):
                    return out
                raise self._translate(exc, 'get_sibling') from exc

    def raw_children(self) -> list['Element']:
        """直接子级，**raw 视图**（walker 逐个走），与建树看到的是同一棵树。

        为什么不能拿 ``children()`` 顶替：``FindAll(Children)`` 与
        ``FindAll(Descendants)`` 走的是**控件视图**，落在非控件元素下面的
        控件对它们不存在。实测任务管理器：整树里明明有
        ``AutomationId='apptab_tables'`` 的 Pane（walker 走到第 3 层），
        但 ``FindAll(Descendants, AutomationId='apptab_tables')`` 返回 0 条 ——
        于是「树上生成的定位符」在验证时必然搜不到，用户看到的就是
        「验证功能坏了」。

        建树用 raw 视图，定位符就必须用 raw 视图复核，否则生成与验证各看一棵
        树。代价是每个兄弟一次往返（``N+1``），和捕获线程的口径一致。
        注意用的是 :attr:`Runtime.raw_walker`（``RawViewWalker``），**不是**
        ``walker``（控件视图）—— 控件视图少一层壳，``Depth`` 会整体错位。
        """
        self._guard_thread()
        try:
            raw = self._runtime.raw_walker.GetFirstChildElement(self._raw)
        except Exception as exc:              # noqa: BLE001
            if is_null_pointer(exc):
                return []
            raise self._translate(exc, 'get_raw_children') from exc
        out = []
        while True:
            raw = _alive(raw)
            if raw is None:
                return out
            out.append(Element(self._runtime, raw))
            try:
                raw = self._runtime.raw_walker.GetNextSiblingElement(raw)
            except Exception as exc:          # noqa: BLE001
                if is_null_pointer(exc):
                    return out
                raise self._translate(exc, 'get_raw_sibling') from exc

    def descendants(self, *, cached: bool = True, fields=None) -> list['Element']:
        """全部后代，扁平列表。"""

        return self.find_all(scope=SCOPE_DESCENDANTS, cached=cached, fields=fields)

    def first_child(self) -> 'Element | None':
        """第一个直接子元素；没有子级返回 None。

        走 **raw 视图** walker 的 ``GetFirstChildElement``：只问一个，不枚举整批。
        必须和 :meth:`raw_children`（建树）与 ``gcs.model._children``（重认）同一个
        视图 —— 这三处口径一旦分叉，「有没有子级」的答案就和「子级是谁」对不上：
        控件视图会把非控件壳层（任务管理器的 ``TmWindow``）连带吞掉，只看控件视图
        会得到「没有子级」，而 raw 名册里明明有一层壳；那一行于是被
        ``has_children is False`` 永久剪枝（``loaded=True``），树里再也补不回来。
        """
        try:
            raw = self._runtime.raw_walker.GetFirstChildElement(self._raw)
        except Exception as exc:              # noqa: BLE001
            if is_null_pointer(exc):
                return None
            raise self._translate(exc, 'get_first_child') from exc
        raw = _alive(raw)
        return None if raw is None else Element(self._runtime, raw)

    def _walk_one(self, method: str):
        """走一次 raw 视图 walker 拿单个邻居；NULL 指针一律当「没有」。

        导航三兄弟（末子 / 上一个兄弟 / 下一个兄弟）与 :meth:`parent`、
        :meth:`first_child` 同一套口径：都是**原始视图**、都只问一个、都不枚举整批。
        非空结果过一次 ``_alive`` —— comtypes 在元素刚失效时可能回一个空壳而不是
        抛错，交给调用方去读它才会炸，不如在这里就判掉。
        """
        try:
            raw = getattr(self._runtime.raw_walker, method)(self._raw)
        except Exception as exc:              # noqa: BLE001
            if is_null_pointer(exc):
                return None
            raise self._translate(exc, 'walk_' + method) from exc
        raw = _alive(raw)
        return None if raw is None else Element(self._runtime, raw)

    def last_child(self) -> 'Element | None':
        """最后一个直接子元素；没有子级返回 None（``GetLastChildElement``）。

        **别指望它省钱**（0.2.22 实测，批量靶 21 个直接子级）：走 walker 拿末子
        100.5 ms，``children()[-1]`` 只要 33.2 ms —— WinForms 的 provider 在
        ``GetLastChildElement`` 内部正是把子级枚举了一遍，还多付一次代理映射。
        它存在是为了**语义**（老库 ``GetLastChildControl`` 的对应物、要不回整批时
        也能取到最后一项），不是为了快。要快就 ``children()``。

        子级多且只要最后一个 → 仍然 ``children()[-1]``；子级上万且只要相邻 →
        :meth:`next_sibling`（那一条实测 1.4 ms）。
        """
        return self._walk_one('GetLastChildElement')

    def next_sibling(self) -> 'Element | None':
        """下一个兄弟（``GetNextSiblingElement``）；没有则 None。

        这一条**真的**比枚举快（0.2.22 实测，批量靶 21 个直接子级）：
        走一步 1.4 ms，``children()[1]`` 要 33.0 ms —— 24×。列表里逐行走表
        （「下一个」按钮连点、遍历同级项）优先用它，别反复 ``children()``。
        """
        return self._walk_one('GetNextSiblingElement')

    def previous_sibling(self) -> 'Element | None':
        """上一个兄弟（``GetPreviousSiblingElement``）；没有则 None。"""
        return self._walk_one('GetPreviousSiblingElement')

    # ---------------------------------------------------------------- 文本

    def document_text(self, *, limit: int = 0) -> str:
        """TextPattern 正文（``DocumentRange.GetText(-1)``）。

        不支持 Text 模式就抛 :class:`UiaPatternUnsupported` —— 这里**不做**
        「退回去读 Name」的猜测（Name 常常是标签），要兜底请用 :meth:`text`。
        ``limit > 0`` 时按字符截断并补省略号。
        """
        self._guard_thread()
        pattern = self.pattern(PATTERN_IDS['Text'])
        if pattern is None:
            raise UiaPatternUnsupported('控件不支持 Text 模式', op='document_text')
        return _clip(_range_text(pattern), limit)

    def text(self, *, limit: int = 0) -> str:
        """控件文本：Text 正文 → Value → Name，全落空返回空串。

        顺序不是随手定的：编辑框的 ``Name`` 常是旁边的标签而不是内容，所以
        ``Value`` 必须排在 ``Name`` 前面；文档类控件只有 Text 模式有正文。

        「读到空」返回 ``''``，「读不到」（元素失效 / 越权）照常抛
        :class:`UiaError` —— 两者混为一谈，上层就会把失效当成空值静默吞掉。
        """
        self._guard_thread()
        pattern = self.pattern(PATTERN_IDS['Text'])
        if pattern is not None:
            text = _range_text(pattern)
            if text:
                return _clip(text, limit)
        pattern = self.pattern(PATTERN_IDS['Value'])
        if pattern is not None:
            try:
                value = _value_of(pattern)
            except Exception as exc:          # noqa: BLE001
                raise self._translate(exc, 'text', detail='value') from exc
            if value:
                return _clip(str(value), limit)
        return _clip(self.name, limit)

    # ---------------------------------------------------------------- 显示

    def summary(self) -> str:
        """一行摘要，日志与异常信息里用。"""
        try:
            label = self.name or self.automation_id or self.class_name
            return f'<{self.control_type_name} {label!r} class={self.class_name!r}>'
        except UiaError:
            return '<元素已失效>'

    def __repr__(self) -> str:
        mode = 'cached' if self.is_cached else 'live'
        return f'Element({mode}, {self.summary()})'
