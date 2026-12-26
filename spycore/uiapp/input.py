"""鼠标与键盘输入：SendInput 的一层薄封装。

老包把这件事包在 ``ctl.Click()`` 里，于是「能不能点」和「怎么找到它」被绑
死在一起。这里拆开：找元素是 :mod:`spycore.uiapp.locator` 的事，落手是这里的
事，中间由 :mod:`spycore.uiapp.actions` 编排。

**坐标一律是物理屏幕像素**（与 UIA 的 ``BoundingRectangle`` 同一套），
内部再按 ``SM_XVIRTUALSCREEN`` 换算成 SendInput 要的 0~65535 归一化值 ——
多显示器、负坐标（副屏在主屏左边/上边）都在这一处收敛。

**不做**：不改光标位置以外的输入状态（不锁键盘、不阻塞用户输入）、
不做全局钩子、不模拟其它设备。按键文本只认单字符 + 一组命名键。
"""
from __future__ import annotations

import contextlib
import ctypes
import time
from ctypes import wintypes

user32 = ctypes.WinDLL('user32', use_last_error=True)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_ABSOLUTE = 0x8000
#: 把 ``ABSOLUTE`` 的 0~65535 解释成**整块虚拟桌面**而不是主屏。
#: 少了它，双屏时所有 x 会按主屏宽度折算（实测 883 → 441，副屏完全点不到）。
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

#: 双击两次按下的间隔上限（Windows 默认双击时间 500ms）。
DOUBLE_CLICK_GAP = 0.05

#: 命名键 → 虚拟键码。只收真的常用、且语义明确的。
NAMED_KEYS = {
    'ENTER': 0x0D, 'RETURN': 0x0D, 'TAB': 0x09, 'ESC': 0x1B, 'ESCAPE': 0x1B,
    'SPACE': 0x20, 'BACKSPACE': 0x08, 'DELETE': 0x2E, 'DEL': 0x2E,
    'INSERT': 0x2D, 'HOME': 0x24, 'END': 0x23,
    'LEFT': 0x25, 'UP': 0x26, 'RIGHT': 0x27, 'DOWN': 0x28,
    'PAGEUP': 0x21, 'PAGEDOWN': 0x22, 'CAPSLOCK': 0x14,
    'F1': 0x70, 'F2': 0x71, 'F3': 0x72, 'F4': 0x73, 'F5': 0x74, 'F6': 0x75,
    'F7': 0x76, 'F8': 0x77, 'F9': 0x78, 'F10': 0x79, 'F11': 0x7A, 'F12': 0x7B,
}

#: 需要按住不放的修饰键。
MODIFIER_KEYS = {'SHIFT': 0x10, 'CTRL': 0x11, 'CONTROL': 0x11,
                 'ALT': 0x12, 'WIN': 0x5B, 'LWIN': 0x5B, 'RWIN': 0x5C}


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [('dx', wintypes.LONG), ('dy', wintypes.LONG),
                ('mouseData', wintypes.DWORD), ('dwFlags', wintypes.DWORD),
                ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.POINTER(wintypes.ULONG))]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD),
                ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD),
                ('dwExtraInfo', ctypes.POINTER(wintypes.ULONG))]


class _INPUTUNION(ctypes.Union):
    _fields_ = [('mi', _MOUSEINPUT), ('ki', _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [('type', wintypes.DWORD), ('u', _INPUTUNION)]


def _send(*inputs: _INPUT) -> None:
    """一次 SendInput 送出一批事件（要么整批进去，要么整批不进）。"""
    if not inputs:
        return
    array = (_INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), array, ctypes.sizeof(_INPUT))
    if sent != len(inputs):
        raise OSError(ctypes.get_last_error(), f'SendInput 只送出了 {sent}/{len(inputs)} 个事件')


def _mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> _INPUT:
    return _INPUT(type=INPUT_MOUSE,
                  u=_INPUTUNION(mi=_MOUSEINPUT(dx=dx, dy=dy, mouseData=data,
                                               dwFlags=flags, time=0,
                                               dwExtraInfo=None)))


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> _INPUT:
    return _INPUT(type=INPUT_KEYBOARD,
                  u=_INPUTUNION(ki=_KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags,
                                               time=0, dwExtraInfo=None)))


# ------------------------------------------------------------------ 坐标换算


def virtual_screen() -> tuple[int, int, int, int]:
    """虚拟屏幕矩形 ``(left, top, width, height)`` —— 多显示器合成后的整块。"""
    left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    width = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN) or 1
    height = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN) or 1
    return left, top, width, height


def normalize(x: int, y: int) -> tuple[int, int]:
    """物理像素 → SendInput 的 0~65535 绝对坐标。

    负坐标（副屏在主屏左侧）必须先减掉虚拟屏原点，否则点会跑到主屏上去 ——
    ``MOUSEEVENTF_ABSOLUTE`` 认的是「虚拟屏内的比例」，不是带符号的屏幕坐标。
    除数用宽高本身（不是 ``宽 - 1``）：这样屏幕正中正好落在 32768 附近，
    与系统把 ``65535`` 当右/下边界的行为一致。
    """
    left, top, width, height = virtual_screen()
    nx = int(round((x - left) * 65535 / max(1, width)))
    ny = int(round((y - top) * 65535 / max(1, height)))
    return max(0, min(65535, nx)), max(0, min(65535, ny))


# ---------------------------------------------------------------------- 鼠标


def move_to(x: int, y: int) -> None:
    nx, ny = normalize(x, y)
    _send(_mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, nx, ny))


# ------------------------------------------------------- 拟人轨迹（可选开关）

#: 默认**不**拟人：直接定位，一次 SendInput 到位（实测 2.7 ms / 次）。
#: 要模拟人手轨迹（拖拽、演示、绕过部分应用的「瞬移即非真人」试探）就打开开关。
HUMAN_LIKE = False

#: 拟人轨迹默认参数：16 步、总时长 0.10 s，缓入缓出。手感接近老包
#: ``Control.Click(simulateMove=True)`` 的平滑移动（实测它 110 ms 起步）。
HUMAN_LIKE_STEPS = 16
HUMAN_LIKE_DURATION = 0.10


class _POINT(ctypes.Structure):
    _fields_ = [('x', wintypes.LONG), ('y', wintypes.LONG)]


def cursor_pos() -> tuple[int, int] | None:
    """当前光标的物理屏幕坐标；拿不到时返回 ``None``（调用方退回直接定位）。"""
    point = _POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        return None
    return point.x, point.y


def human_like_profile() -> dict:
    """当前拟人配置快照（开关 + 步数 + 总时长）。"""
    return {'enabled': HUMAN_LIKE, 'steps': HUMAN_LIKE_STEPS,
            'duration': HUMAN_LIKE_DURATION}


def set_human_like(enabled: bool = True, *, steps: int | None = None,
                   duration: float | None = None) -> dict:
    """开关拟人轨迹，返回**改动前**的配置，便于改回来。"""
    global HUMAN_LIKE, HUMAN_LIKE_STEPS, HUMAN_LIKE_DURATION
    old = human_like_profile()
    HUMAN_LIKE = bool(enabled)
    if steps is not None:
        HUMAN_LIKE_STEPS = max(1, int(steps))
    if duration is not None:
        HUMAN_LIKE_DURATION = max(0.0, float(duration))
    return old


@contextlib.contextmanager
def human_like(enabled: bool = True, *, steps: int | None = None,
               duration: float | None = None):
    """只在一段代码里拟人，退出自动还原::

        with input.human_like():
            input.click_center(rect)
    """
    old = set_human_like(enabled, steps=steps, duration=duration)
    try:
        yield
    finally:
        set_human_like(old['enabled'], steps=old['steps'],
                       duration=old['duration'])


def _ease(fraction: float) -> float:
    """缓入缓出（smoothstep）：两头慢、中间快，跟人手加速再减速的样子一致。"""
    return fraction * fraction * (3.0 - 2.0 * fraction)


def _move_human(x: int, y: int, *, steps: int | None = None,
                duration: float | None = None) -> bool:
    """拟人轨迹移动；返回**光标是否已经精确落在 (x, y)**。

    返回值是给 :func:`click` 用的：末尾那步 ``factor = ease(1) = 1`` 一定精确
    落点，调用方不必再补一次 ``move_to`` —— 0.2.14 前无条件补了，等于每次拟人
    点击多一次 ``SendInput``（17 步移动 / 18 次调用，第三方复核 2026-12-26
    建议-3 抓到）。
    """
    steps = HUMAN_LIKE_STEPS if steps is None else max(1, int(steps))
    duration = HUMAN_LIKE_DURATION if duration is None else max(0.0, float(duration))
    start = cursor_pos()
    if start is None or steps <= 1 or duration <= 0:
        move_to(x, y)
        return True
    sx, sy = start
    if (sx, sy) == (x, y):
        return True
    slice_seconds = duration / steps
    for index in range(1, steps + 1):
        factor = _ease(index / steps)
        move_to(round(sx + (x - sx) * factor), round(sy + (y - sy) * factor))
        if index < steps:
            time.sleep(slice_seconds)
    return True


def click(x: int, y: int, *, button: str = 'left', count: int = 1,
          human: bool | None = None, hold: float = 0.0) -> None:
    """在物理坐标点一下（不改光标位置以外的输入状态）。

    ``human`` 为 ``None`` 时跟随全局开关 :data:`HUMAN_LIKE`；显式给 ``True``/
    ``False`` 只影响这一次点击。

    ``hold`` 是左键按下与抬起之间的间隔（秒）。默认 0：按下即抬起，28 µs 级。
    要给应用留反应时间（某些老 Win32 控件靠按住时长判定长按/双击）就传 ``0.05``
    —— 注意老包 ``Click()`` 把 ``0.05`` **写死**，`waitTime=0` 也去不掉，这是它
    每次点击比本层多出 50 ms 的原因。
    """
    if button not in ('left', 'right'):
        raise ValueError(f'不支持的按键 {button!r}')
    down, up = ((MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP) if button == 'left'
                else (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP))
    nx, ny = normalize(x, y)
    if human is None:
        human = HUMAN_LIKE
    landed = _move_human(x, y) if human else False
    if not landed:
        move_to(x, y)
    if hold > 0:
        for index in range(max(1, count)):
            if index:
                time.sleep(DOUBLE_CLICK_GAP)
            _send(_mouse(down, nx, ny))
            time.sleep(hold)
            _send(_mouse(up, nx, ny))
        return
    events = []
    for index in range(max(1, count)):
        if index:
            time.sleep(DOUBLE_CLICK_GAP)
        events.append(_mouse(down, nx, ny))
        events.append(_mouse(up, nx, ny))
    _send(*events)


def click_center(rect, *, button: str = 'left', count: int = 1,
                 human: bool | None = None, hold: float = 0.0) -> tuple[int, int]:
    """在一个 ``(left, top, right, bottom)`` 矩形中心点一下，返回点到的坐标。

    矩形宽或高为 0（元素被裁成一条线/一个点）时仍然可点：中点就是那个点。
    ``human`` 同 :func:`click`：不传就跟随全局开关。
    """
    left, top, right, bottom = rect
    x = (left + right) // 2
    y = (top + bottom) // 2
    kwargs = {'button': button, 'count': count}
    if human is not None:
        kwargs['human'] = human
    if hold:
        kwargs['hold'] = hold
    click(x, y, **kwargs)
    return x, y


# ---------------------------------------------------------------------- 键盘


def parse_keys(text: str) -> list[tuple[str, str]]:
    """把 ``'abc{ENTER}{SHIFT}a'`` 拆成 ``[('text','a'), ('key','ENTER'), ...]``。

    只认 ``{NAME}`` 命名键与普通字符；``{{`` / ``}}`` 是字面量花括号。认不出的
    命名键直接抛错 —— 悄悄跳过等于「发了一半」，用户看到的是「按键没反应」。
    """
    tokens: list[tuple[str, str]] = []
    buffer = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == '{':
            if text[index:index + 2] == '{{':
                buffer.append('{')
                index += 2
                continue
            end = text.find('}', index + 1)
            if end < 0:
                raise ValueError('按键序列里有没闭合的 {')
            name = text[index + 1:end]
            upper = name.strip().upper()
            if upper not in NAMED_KEYS and upper not in MODIFIER_KEYS:
                raise ValueError(f'不认识的按键名 {{{name}}}')
            if buffer:
                tokens.append(('text', ''.join(buffer)))
                buffer = []
            tokens.append(('key', upper))
            index = end + 1
            continue
        if char == '}' and text[index:index + 2] == '}}':
            buffer.append('}')
            index += 2
            continue
        buffer.append(char)
        index += 1
    if buffer:
        tokens.append(('text', ''.join(buffer)))
    return tokens


def send_text(text: str) -> None:
    """按字符发（走 UNICODE 扫描码，不受输入法/键盘布局影响）。"""
    if not text:
        return
    events = []
    for char in text:
        code = ord(char)
        events.append(_key(scan=code, flags=KEYEVENTF_UNICODE))
        events.append(_key(scan=code, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    _send(*events)


def send_vk(vk: int) -> None:
    _send(_key(vk=vk), _key(vk=vk, flags=KEYEVENTF_KEYUP))


def send_keys(text: str) -> None:
    """发一串按键：命名键逐个按，普通文本整段按字符发。

    ``{SHIFT}`` 这类修饰键在这里只做「单次按下抬起」——组合键（``^c``、
    ``{CTRL}a``）不在本层实现，等真有需求再加，免得先写一套猜的语义。
    """
    for kind, value in parse_keys(text):
        if kind == 'text':
            send_text(value)
        elif value in MODIFIER_KEYS:
            send_vk(MODIFIER_KEYS[value])
        else:
            send_vk(NAMED_KEYS[value])
