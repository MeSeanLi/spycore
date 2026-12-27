"""窗口级小工具：置前、显示/最小化/最大化、取矩形、关窗。

只做 UIA 层自己需要用、而 UIA 又给不了的四五件事（UIA 有 ``WindowPattern``，
但「把窗口拉到前台」「最小化」这类是 Win32 的活）。全部走 ``ctypes`` +
``user32``，**不引入 pywin32** —— 包里多一个二进制依赖，就多一份别人装不上的
理由。

参数接受两种东西：``int`` 句柄，或任意带 ``native_window_handle`` 的元素
（:class:`~spycore.uiapp.element.Element` 就有）。元素上取不到句柄时抛
:class:`UiaError`，不返回 ``False`` 让人以为「调用失败」。
"""

from __future__ import annotations

import ctypes
import sys

from .errors import UiaError

#: ShowWindow 的常用命令值（WinUser.h）。
SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9
SW_MAXIMIZE = 3

#: WM_CLOSE
WM_CLOSE = 0x0010




__all__ = [
    'close',
    'foreground',
    'hwnd_of',
    'is_minimized',
    'maximize',
    'minimize',
    'rect',
    'show',
    'title',
]

def _user32():
    if not sys.platform.startswith('win'):
        raise OSError('spycore.uiapp.window 只在 Windows 上可用')
    return ctypes.windll.user32


def hwnd_of(target) -> int:
    """取出 HWND：int 原样返回，元素读 ``native_window_handle``。"""
    if isinstance(target, int):
        if target <= 0:
            raise UiaError(f'句柄无效：{target}', op='window')
        return target
    handle = getattr(target, 'native_window_handle', None)
    if not handle:
        raise UiaError('元素没有原生窗口句柄（不是窗口，或已失效）', op='window')
    return int(handle)


def foreground(target) -> bool:
    """把窗口置前。被系统前台锁挡下时返回 False（这不是错误，是策略）。"""
    return bool(_user32().SetForegroundWindow(hwnd_of(target)))


def show(target, *, restore: bool = True) -> bool:
    """显示窗口；``restore=True`` 时连最小化一起还原。"""
    return bool(_user32().ShowWindow(hwnd_of(target), SW_RESTORE if restore else SW_SHOW))


def minimize(target) -> bool:
    """最小化窗口（``ShowWindow(SW_MINIMIZE)``）。返回系统的布尔结果。"""
    return bool(_user32().ShowWindow(hwnd_of(target), SW_MINIMIZE))


def maximize(target) -> bool:
    """最大化窗口（``ShowWindow(SW_MAXIMIZE)``）。返回系统的布尔结果。"""
    return bool(_user32().ShowWindow(hwnd_of(target), SW_MAXIMIZE))


def is_minimized(target) -> bool:
    """窗口是否处于最小化（``IsIconic``）。

    最小化的窗口在 UIA 里通常读不到子树，也点不到——先 ``show()`` 再动它。
    """
    return bool(_user32().IsIconic(hwnd_of(target)))


def rect(target):
    """屏幕坐标 ``(left, top, right, bottom)``；取不到返回 ``None``。

    这里返回 ``None`` 而不是抛异常：窗口刚销毁时这是正常时序，调用方
    多半只是要「跳过这个窗口」。
    """

    class RECT(ctypes.Structure):
        _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                    ('right', ctypes.c_long), ('bottom', ctypes.c_long)]

    box = RECT()
    ok = _user32().GetWindowRect(hwnd_of(target), ctypes.byref(box))
    if not ok:
        return None
    return (int(box.left), int(box.top), int(box.right), int(box.bottom))


def title(target) -> str:
    """窗口标题（``GetWindowTextW``）。空标题返回空串。"""
    buf = ctypes.create_unicode_buffer(512)
    _user32().GetWindowTextW(hwnd_of(target), buf, 512)
    return buf.value


def close(target) -> bool:
    """投递 ``WM_CLOSE``（不阻塞、不强杀）。关没关掉请看 :func:`wait_gone`。"""
    return bool(_user32().PostMessageW(hwnd_of(target), WM_CLOSE, 0, 0))
