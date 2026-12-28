"""屏幕范围：一个坐标是否真的落在某块显示器上。

为什么需要这一层：``IUIAutomation.ElementFromPoint`` 对**没有显示器覆盖**的坐标
不会失败，它会回一个元素——实测 (-500, 500) 回的是主屏桌面，矩形 (0,0,1920,1080)。
拿这个结果当命中，等于把「鼠标不在任何屏幕上」当成「点到了一个有效控件」，
提示卡会莫名其妙贴在主屏左上角。所以在进 UIA 之前先用 Win32 把这种点挡掉。

纯 Win32 查询（``GetSystemMetrics`` 四条），零 COM 调用，2µs 量级。
"""

from __future__ import annotations

import ctypes

from . import diag
import threading
import time

_u32 = ctypes.WinDLL('user32', use_last_error=True)

#: 每线程的 DPI 上下文缓存（``aware`` = 当前线程是不是 per-monitor v2）。
#: ``None`` 表示「不知道，下次判断时问系统」。
_TLS = threading.local()

#: 「这台机器所有显示器都是 96 DPI 吗」的缓存：(结论, 采样时刻)。
#: 全是 96 时，不感知的线程读坐标也**不会被虚拟化**，因此钉上下文纯粹是白花钱。
#: 带 2 秒 TTL：改缩放后最多脏 2 秒（改了缩放也可以直接调
#: :func:`refresh_thread_dpi_state` 立刻失效），代价摊到每次读只有一次时间比较。
_SCALE_TTL = 2.0
_scale_all_96 = [None, 0.0]

try:
    _shcore = ctypes.WinDLL('shcore', use_last_error=True)
    _shcore.GetDpiForMonitor.argtypes = [
        ctypes.c_void_p, ctypes.c_int,
        ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint)]
    _shcore.GetDpiForMonitor.restype = ctypes.c_long
except (AttributeError, OSError):             # Win7
    _shcore = None

MDT_EFFECTIVE_DPI = 0

# DPI 上下文两条 API 的 argtypes/restype **只在 import 时配一次**。
# 早先写在 pin_thread_dpi_awareness() 里，每次读 rect 都要重设两遍 argtypes，
# 而同进程 A/B 显示正是这部分让 ``rect`` 比老包慢 13%（0.153 ms vs 0.136 ms）。
try:
    _SET_CTX = _u32.SetThreadDpiAwarenessContext
    _SET_CTX.argtypes = [ctypes.c_void_p]
    _SET_CTX.restype = ctypes.c_void_p
    _GET_CTX = _u32.GetThreadDpiAwarenessContext
    _GET_CTX.restype = ctypes.c_void_p
    # 判定「当前上下文等不等于目标」必须用它，不能比句柄值：真机实测
    # GetThreadDpiAwarenessContext 回的是内部句柄（见过 34、24592），
    # 跟 -4 这种预定义常量压根不等，直接比会把「已感知」误判成「没感知」。
    _ARE_EQUAL = _u32.AreDpiAwarenessContextsEqual
    _ARE_EQUAL.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _ARE_EQUAL.restype = ctypes.c_bool
except AttributeError:                        # Win7/8
    _SET_CTX = _GET_CTX = _ARE_EQUAL = None

#: DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 的句柄值（负数是官方约定）
PER_MONITOR_V2 = -4
_TARGET_CTX = ctypes.c_void_p(PER_MONITOR_V2)

#: GetSystemMetrics 的虚拟屏四项（SM_XVIRTUALSCREEN…）
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79




__all__ = [
    'contains_point',
    'monitor_dpis',
    'physical_coords',
    'pin_thread_dpi_awareness',
    'refresh_thread_dpi_state',
    'restore_thread_dpi_awareness',
    'virtual_bounds',
]

def virtual_bounds() -> tuple[int, int, int, int]:
    """虚拟屏 ``(left, top, right, bottom)``：所有显示器的并集。

    双屏并排时通常是 ``(0, 0, 3840, 1080)``；副屏放到左侧就会是
    ``(-1920, 0, 1920, 1080)``，左边界为负——所以这里必须用 X/Y 原点，
    不能假设从 (0, 0) 起算。

    **调用线程的 DPI 感知会影响结果**：不感知的线程在主屏 125% 时读到的
    ``SM_CXVIRTUALSCREEN`` 是 1536 而不是 1920（被虚拟化成逻辑尺寸）。为了
    让「屏幕范围」这条判断在任何线程上都成立，这里临时把当前线程钉成
    per-monitor、读完再还原，代价是两次 P/Invoke。
    """
    token = pin_thread_dpi_awareness()
    try:
        left = _u32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        top = _u32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        return (left, top,
                left + _u32.GetSystemMetrics(SM_CXVIRTUALSCREEN),
                top + _u32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
    finally:
        restore_thread_dpi_awareness(token)


def contains_point(x: int, y: int, bounds=None) -> bool:
    """点是否落在虚拟屏内（左闭右开）。``bounds`` 可注入，便于回放测试。"""
    left, top, right, bottom = bounds if bounds is not None else virtual_bounds()
    return left <= int(x) < right and top <= int(y) < bottom


def pin_thread_dpi_awareness(context: int = -4):
    """把**当前线程**钉成 per-monitor DPI 感知，返回原上下文（失败返回 None）。

    混合缩放时这一步是必须的：Windows 会给 UNAWARE 调用方虚拟化坐标。实测
    主屏 125% 时，不感知的线程读同一个窗口，``GetWindowRect`` 与 UIA 矩形都给
    ``(200,160,336,608)``，而真实物理矩形是 ``(258,200,412,752)``——差整整 1.25 倍，
    覆盖框会整体缩小并偏到左上。感知级别是**线程**属性，主线程设了不等于 UIA
    工作线程也设了。

    ``context`` 默认 -4（``DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2``）。

    成功钉住之后会顺手把本线程的「是不是已感知」缓存置为 True，
    这样随后的坐标读写不必每次再去问系统（见 :func:`_at_target_context`）。
    """
    if _SET_CTX is None:                     # Win7/8 没有这个 API
        return None
    token = _SET_CTX(ctypes.c_void_p(context))
    _TLS.aware = True
    return token


def restore_thread_dpi_awareness(token) -> None:
    """还原 :func:`pin_thread_dpi_awareness` 之前的行为。``token`` 为 None 时不动。

    还原之后本线程的感知状态回到未知，缓存清空，下次判断重新问系统。
    """
    if not token:
        return
    if _SET_CTX is None:
        return
    _SET_CTX(ctypes.c_void_p(token))
    _TLS.aware = None


def _at_target_context() -> bool:
    """当前线程是不是已经是 per-monitor v2（是则 ``physical_coords`` 不必再钉）。

    单独拎成函数是为了可测：测试可以把它 patch 成 False，验证「该钉的时候确实钉了」。

    **0.4.0 起按线程缓存**：判断一次要两次 P/Invoke
    （``GetThreadDpiAwarenessContext`` + ``AreDpiAwarenessContextsEqual``），
    而 ``Element.rect`` 是最热的访问器，每次都查让 ``rect`` 比老包慢 10%
    （同进程交替 A/B：0.11 ms vs 0.10 ms，差额基本就是这两次调用）。
    缓存规则：本库自己的 ``pin`` / ``restore`` / ``refresh_thread_dpi_state``
    会改写缓存，**外部代码自己切线程上下文时要调
    :func:`refresh_thread_dpi_state` 让缓存失效**——不调的话这边仍按旧结论走，
    坐标可能落回逻辑像素空间。
    """
    if _monitors_all_96():
        # 全屏 96 DPI：不感知的线程读坐标也不会被虚拟化，钉不钉结果一样。
        # 这一条把 rect 每次读的两次 P/Invoke 降到一次时间比较。
        return True
    cached = getattr(_TLS, 'aware', None)
    if cached is not None:
        return cached
    if _GET_CTX is None or _ARE_EQUAL is None:      # Win7/8
        _TLS.aware = False
        return False
    try:
        value = bool(_ARE_EQUAL(_GET_CTX(), _TARGET_CTX))
    except OSError:                                 # pragma: no cover
        value = False
    _TLS.aware = value
    return value


def refresh_thread_dpi_state() -> None:
    """丢掉本线程的 DPI 上下文缓存和「全屏是否 96 DPI」的缓存，下次判断重新采样。

    只在自己（或第三方库）**绕过本库**调过 ``SetThreadDpiAwarenessContext``
    之后需要：本库的 ``pin_thread_dpi_awareness`` / ``restore_thread_dpi_awareness``
    已经自动维护缓存，正常用法不用调这个。``with physical_coords():`` 期间也
    不必调——退出时会自动刷新。

    0.4.0 起这个函数**也清显示器缩放缓存**：改完系统缩放（尤其是多屏混合缩放）
    立刻调一次，就不必等 2 秒 TTL 过期。
    """
    _TLS.aware = None
    _scale_all_96[0] = None
    _scale_all_96[1] = 0.0


def monitor_dpis() -> list:
    """每块显示器的有效 DPI 列表（如 ``[96, 120]``＝主屏 100%、副屏 125%）。

    直接枚举，**不走缓存**，给诊断和测试用。Win7（没有 shcore）返回空表。

    用途：多屏混合缩放下这一条就能回答「我这台机器现在会不会走 96 快路」——
    列表全 96 才会走，只要有一块不是 96，坐标读写一律先钉线程上下文
    （正确性路径），但钉一次之后本线程缓存住结论，后续读不再付 P/Invoke。
    """
    if _shcore is None:
        return []
    try:
        return _scan_monitors_dpi()
    except OSError:
        return []


def _monitors_all_96() -> bool:
    """所有显示器是否都是 96 DPI（带 2 秒缓存）。

    全是 96 时 Windows 不会给不感知的线程虚拟化坐标，``physical_coords`` 里那次
    pin+restore 就是纯开销——``Element.rect`` 同进程 A/B 落后老包 10%
    的量级正好等于这一对 P/Invoke 加一个上下文对象。

    **多屏混合缩放**（一块 100%、一块 125%）时这里返回 False：快路关闭，
    每个线程第一次读写会真的钉一次上下文，之后由 ``_TLS.aware`` 缓存接住，
    稳态开销和全 96 一样只有一次时间比较。

    判不出来（Win7 没有 shcore、枚举失败、一块屏都问不到）时保守返回 ``False``：
    宁可慢一点，不能把逻辑坐标当物理坐标用。
    """
    now = time.monotonic()
    verdict, stamp = _scale_all_96
    if verdict is not None and (now - stamp) < _SCALE_TTL:
        return verdict
    dpis = monitor_dpis()
    result = bool(dpis) and all(v == 96 for v in dpis)
    if not result and _scale_all_96[0] is not False:      # 只在「掉下快路」那一刻记一笔
        if dpis:
            diag.record('screen.fastpath_off_mixed')
        else:
            diag.record('screen.fastpath_off_unknown')
    _scale_all_96[0] = result
    _scale_all_96[1] = now
    return result


def _scan_monitors_dpi() -> list:
    """枚举所有显示器，逐个问有效 DPI，返回 DPI 列表（问不到的屏跳过）。"""
    dpi_values = []

    MonitorEnumProc = ctypes.WINFUNCTYPE(
        ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hmon, _hdc, _rect, _data):
        dx = ctypes.c_uint()
        dy = ctypes.c_uint()
        if _shcore.GetDpiForMonitor(hmon, MDT_EFFECTIVE_DPI,
                                    ctypes.byref(dx), ctypes.byref(dy)) == 0:
            dpi_values.append(int(dx.value))
        return True

    proc = MonitorEnumProc(_cb)
    if not _u32.EnumDisplayMonitors(None, None, proc, None):
        raise ctypes.WinError()
    return dpi_values


class physical_coords:
    """``with physical_coords():`` —— 在这段里读/写的坐标都是**物理像素**。

    为什么要有这一层：坐标在 Windows 上有两个空间。UIA 的
    ``BoundingRectangle``、``GetWindowRect``、``GetSystemMetrics`` 都按**调用线程
    的 DPI 感知级别**给值：不感知（UNAWARE）时被虚拟化成逻辑坐标，125% 缩放下
    同一个窗口给 (200,160,336,608)，物理却是 (258,200,412,752)。而
    ``SetCursorPos`` / ``BitBlt`` 收的是物理像素。两边混用，就会出现
    「框画得准、点得偏 1.25 倍」——0.2.26 刚修完双屏的 0~3px 偏移，这是同一类
    错法的另一个来源，只是倍数更大、只在非 100% 缩放下出现。

    约定：**本库对外吐出的坐标、以及它接收的坐标，一律是物理像素。**
    凡是会碰坐标的入口（``Element.rect``、``clickable_point``、``input.cursor_pos``、
    ``capture.grab``、``input.pixel_color``、``quick.element_from_point``）都套这一层，
    保证「读到的矩形」和「点下去的像素」在同一套空间里。

    代价：两次 P/Invoke（实测 pin+restore 一对 2.3µs），相对于一次 UIA 属性读（~0.12ms）或一次点击
    （~1ms）可以忽略。100% 缩放下无行为变化（不做任何换算，只是让 provider
    别虚拟化）。
    """

    __slots__ = ('_token',)

    def __enter__(self):
        # 快路：线程已经是 per-monitor v2 就什么都不用做（``__token`` 为 0，
        # 退出时走 no-op）。读 rect 这种高频入口因此省掉 set+restore 一对调用。
        # 只有「当前上下文和目标不一样」才真的钉一次。
        if _at_target_context():
            self._token = None
            return self
        self._token = pin_thread_dpi_awareness()
        return self

    def __exit__(self, *exc_info):
        restore_thread_dpi_awareness(self._token)
        self._token = None
        return False

