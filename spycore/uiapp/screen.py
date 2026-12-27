"""屏幕范围：一个坐标是否真的落在某块显示器上。

为什么需要这一层：``IUIAutomation.ElementFromPoint`` 对**没有显示器覆盖**的坐标
不会失败，它会回一个元素——实测 (-500, 500) 回的是主屏桌面，矩形 (0,0,1920,1080)。
拿这个结果当命中，等于把「鼠标不在任何屏幕上」当成「点到了一个有效控件」，
提示卡会莫名其妙贴在主屏左上角。所以在进 UIA 之前先用 Win32 把这种点挡掉。

纯 Win32 查询（``GetSystemMetrics`` 四条），零 COM 调用，2µs 量级。
"""

from __future__ import annotations

import ctypes

_u32 = ctypes.WinDLL('user32', use_last_error=True)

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
    'physical_coords',
    'pin_thread_dpi_awareness',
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
    """
    if _SET_CTX is None:                     # Win7/8 没有这个 API
        return None
    return _SET_CTX(ctypes.c_void_p(context))


def restore_thread_dpi_awareness(token) -> None:
    """还原 :func:`pin_thread_dpi_awareness` 之前的行为。``token`` 为 None 时不动。"""
    if not token:
        return
    if _SET_CTX is None:
        return
    _SET_CTX(ctypes.c_void_p(token))


def _at_target_context() -> bool:
    """当前线程是不是已经是 per-monitor v2（是则 ``physical_coords`` 不必再钉）。

    单独拎成函数是为了可测：测试可以把它 patch 成 False，验证「该钉的时候确实钉了」。
    """
    if _GET_CTX is None or _ARE_EQUAL is None:      # Win7/8
        return False
    try:
        return bool(_ARE_EQUAL(_GET_CTX(), _TARGET_CTX))
    except OSError:                                 # pragma: no cover
        return False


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

