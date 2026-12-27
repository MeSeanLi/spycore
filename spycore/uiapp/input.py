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

from .screen import physical_coords, virtual_bounds

user32 = ctypes.WinDLL('user32', use_last_error=True)
gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)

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
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000

#: 一格滚轮 = 120（Windows 的 WHEEL_DELTA）。
WHEEL_DELTA = 120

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




__all__ = [
    'click',
    'click_center',
    'cursor_pos',
    'drag',
    'human_like',
    'human_like_profile',
    'move_to',
    'normalize',
    'parse_keys',
    'pixel_color',
    'send_keys',
    'send_text',
    'send_vk',
    'set_human_like',
    'virtual_screen',
    'wheel',
]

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
    """组一个鼠标事件。``data`` 先按 32 位无符号收敛。

    滚轮向下是**负** delta，而 ``mouseData`` 是 ``DWORD``：直接把 -120 塞进
    ctypes 会抛 ``ArgumentError``（超出取值范围），所以统一 ``& 0xFFFFFFFF``
    转成补码。这跟 Win32 里 ``(DWORD)-120`` 是同一件事。
    """
    return _INPUT(type=INPUT_MOUSE,
                  u=_INPUTUNION(mi=_MOUSEINPUT(dx=dx, dy=dy,
                                               mouseData=int(data) & 0xFFFFFFFF,
                                               dwFlags=flags, time=0,
                                               dwExtraInfo=None)))


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> _INPUT:
    return _INPUT(type=INPUT_KEYBOARD,
                  u=_INPUTUNION(ki=_KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags,
                                               time=0, dwExtraInfo=None)))


# ------------------------------------------------------------------ 坐标换算


def virtual_screen() -> tuple[int, int, int, int]:
    """虚拟屏幕矩形 ``(left, top, width, height)`` —— 多显示器合成后的整块。

    走 :func:`spycore.uiapp.screen.virtual_bounds`（那里临时钉 per-monitor DPI）：
    不感知的线程在 125% 缩放下读到的是 1536 而不是 1920，那会让 ``normalize``
    算出的绝对坐标整体偏掉。
    """
    left, top, right, bottom = virtual_bounds()
    return left, top, (right - left) or 1, (bottom - top) or 1


def normalize(x: int, y: int) -> tuple[int, int]:
    """物理像素 → SendInput 的 0~65535 绝对坐标。

    负坐标（副屏在主屏左侧）必须先减掉虚拟屏原点，否则点会跑到主屏上去 ——
    ``MOUSEEVENTF_ABSOLUTE`` 认的是「虚拟屏内的比例」，不是带符号的屏幕坐标。

    除数用 ``宽 - 1`` / ``高 - 1``，因为系统把 ``65535`` 解释成**右下角那一列/那一行
    像素**（等价于 ``x = 宽 - 1``）。以前用「宽高本身」当除数，看似更「居中」，
    实际会系统性偏一个像素：3840 宽屏上点 168 会落在 167
    （2026-12-27 实测 ``bench/click_semantics.py``：``center=(168,163)`` →
    ``GetCursorPos`` 回来 ``(167,162)``）。改成 ``宽 - 1`` 后往返可逆：
    ``round(x * 65535 / (宽 - 1))`` 再还原回像素仍是 ``x``，点 1 像素宽的目标不再丢。
    """
    left, top, width, height = virtual_screen()
    nx = int(round((x - left) * 65535 / max(1, width - 1)))
    ny = int(round((y - top) * 65535 / max(1, height - 1)))
    return max(0, min(65535, nx)), max(0, min(65535, ny))


# ---------------------------------------------------------------------- 鼠标


def move_to(x: int, y: int, *, raw: bool = False) -> None:
    """把光标移到物理像素 ``(x, y)``。

    默认走 ``SetCursorPos``：**像素级精确**。2026-12-27 在 3840×1080 双屏机上标定
    （``D:\\DoubaoOut\\_calib_click.py``，6 个采样点各 5 次）：

    - ``SendInput`` 0~65535 绝对坐标：只中 **2/6**，168 落 167、1919 落 1920、
      100 与 1920 一列干脆不中 —— 比例换算在双屏虚拟桌面上系统性偏 0~3 px，
      点 1 px 宽的树分隔条、单像素边框会直接点空。
    - ``SetCursorPos``：**6/6**，而且更快（0.93~1.33 ms vs 0.86~3.38 ms）。

    ``raw=True`` 保留旧的 ``SendInput`` 绝对坐标路：需要「真实输入流」被
    Raw Input 看见时（少数游戏/驱动级钩子只认 ``SendInput``）用它，代价是
    上面那 0~3 px 偏差。
    """
    if not raw:
        try:
            if user32.SetCursorPos(int(x), int(y)):
                return
        except Exception:                     # noqa: BLE001  退回 SendInput
            pass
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
    """当前光标的物理屏幕坐标；拿不到时返回 ``None``（调用方退回直接定位）。

    读的时候临时钉 per-monitor DPI —— 不感知的线程调 ``GetCursorPos`` 拿到的是
    虚拟化逻辑坐标，会和 :attr:`Element.rect`（物理）对不上，1.25 倍差。
    """
    point = _POINT()
    with physical_coords():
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
    if button not in ('left', 'right', 'middle'):
        raise ValueError(f'不支持的按键 {button!r}')
    down, up = {'left': (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
                'right': (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
                'middle': (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP)}[button]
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


def wheel(clicks: int, x: int | None = None, y: int | None = None, *,
          horizontal: bool = False) -> None:
    """滚轮：``clicks`` 正数向上/向右，负数向下/向左；一格 = 1。

    给了 ``x, y`` 就先把光标移过去（先移后滚，事件才落在目标下），否则滚当前
    光标位置下的窗口 —— 与真实鼠标一致。``horizontal=True`` 走横滚
    （``MOUSEEVENTF_HWHEEL``，Win Vista 起支持；部分老程序不响应）。

    老包没有对等件（它的 ``Control.Scroll`` 只在有 ScrollPattern 的控件上有效），
    有些窗口/列表根本不实现 ScrollPattern，只有滚轮事件能动 —— 这就是它的用途。

    **连续调用会被合并**：无间隔连发 ``wheel(-1)`` + ``wheel(2)``，目标窗口实测
    只收到一条 ``WHEEL delta=120``（``-120+240``，WB 第六轮复核
    ``evidence/capture_0224.json`` → ``wheel_events``）。这是 Win32 消息队列在
    合成同向事件，不是本层丢包。要逐格生效就在两次调用之间 sleep（0.01~0.02 s
    通常够）；想一次滚多格就直接给 ``clicks=±N``，别再循环。
    """
    clicks = int(clicks)
    if not clicks:
        raise ValueError('clicks 不能为 0')
    if x is not None and y is not None:
        move_to(int(x), int(y))
    flags = MOUSEEVENTF_HWHEEL if horizontal else MOUSEEVENTF_WHEEL
    _send(_mouse(flags, 0, 0, clicks * WHEEL_DELTA))


def drag(start: tuple[int, int], end: tuple[int, int], *, button: str = 'left',
         steps: int = 0, human: bool | None = None, step_delay: float = 0.0) -> None:
    """从 ``start`` 拖到 ``end``（物理像素）：按下 → 走 → 抬起。

    ``steps`` 是中间移动的分段数：0 表示「按下后直接跳到位再抬起」（最快，多数
    自绘列表的拖拽都吃这一套）；拖到自绘控件（画板、时间轴、可拖动排序列表）
    上时给 8~20，让它收到 ``WM_MOUSEMOVE`` 序列 —— 一次性跳到位会被当成「没移」。

    ``human=None`` 跟随全局拟人化开关（会走缓动曲线，代价几十毫秒级）；
    拖拽本身对轨迹敏感，所以这里**不**默认开。

    ``step_delay``（0.2.25）：每段移动之间停多久（秒），默认 0 = 不停。
    **为什么需要它**：Win32 会把同一消息队列里紧邻的 ``WM_MOUSEMOVE`` 合并，
    无间隔连发 8 段时目标窗口实测只收到 2~3 条（WB 第六轮复核，
    ``evidence/capture_0224.json`` → ``drag_stepped_events``）；同理
    ``wheel(-1)`` 紧跟 ``wheel(2)`` 会被合成一条 ``delta=120``。要逐段轨迹/逐格
    滚轮就自己给间隔（0.01~0.02 s 通常够），或者调用方在两格之间自己 sleep。

    失败安全：中途抛异常也一定补一次「抬起」——否则整个系统会停在「左键按住」
    状态，用户手动也点不动，这是这类脚本最容易造成的现场事故。
    """
    if button not in ('left', 'right', 'middle'):
        raise ValueError(f'不支持的按键 {button!r}')
    if step_delay < 0:
        raise ValueError('step_delay 不能为负')
    down, up = {'left': (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
                'right': (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
                'middle': (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP)}[button]
    sx, sy = int(start[0]), int(start[1])
    ex, ey = int(end[0]), int(end[1])
    nx, ny = normalize(sx, sy)
    if human is None:
        human = HUMAN_LIKE
    if human:
        _move_human(sx, sy)
    move_to(sx, sy)
    _send(_mouse(down, nx, ny))
    try:
        steps = max(0, int(steps))
        if steps == 0:
            move_to(ex, ey)
        else:
            for index in range(1, steps + 1):
                move_to(sx + (ex - sx) * index // steps,
                        sy + (ey - sy) * index // steps)
                if step_delay:
                    time.sleep(step_delay)
    finally:
        _send(_mouse(up, *normalize(ex, ey)))


def pixel_color(x: int, y: int) -> tuple[int, int, int] | None:
    """取屏幕上某点的颜色 ``(r, g, b)``；坐标不在任何显示器上返回 None。

    走 ``GetDC(0) + GetPixel``：不需要 UIA，也不需要目标进程配合，被别的
    窗口盖住时读到的是**看得见的那一层**（这正是「取色」的语义）。
    坐标落在所有显示器之外返回 ``None``（先按虚拟屏幕矩形判，不依赖 GDI 的
    ``CLR_INVALID`` —— 那个在现代 Windows 上不可靠）。要判断「这个
    控件显示成什么颜色」用它，比去读 ``BoundingRectangle`` 猜靠谱。

    DPI 注意：入参是物理像素，取色时临时钉 per-monitor DPI，与 ``rect`` /
    ``click`` 同一套坐标（100% 缩放下行为不变）。
    """
    x = int(x)
    y = int(y)
    # 先自己判边界：Win8 之后 GetPixel 对桌面外的点**不一定**返回 CLR_INVALID，
    # 本机实测 (-90000, -90000) 拿回 0x00FFFFFF（纯白）。只靠 CLR_INVALID 判断会把
    # 「屏幕外」当「这块是白的」交给上层，比报错更难查。
    left, top, width, height = virtual_screen()
    if not (left <= x < left + width and top <= y < top + height):
        return None
    with physical_coords():
        hdc = user32.GetDC(None)
        if not hdc:
            return None
        try:
            color = gdi32.GetPixel(hdc, x, y)
        finally:
            user32.ReleaseDC(None, hdc)
    if color == 0xFFFFFFFF:              # CLR_INVALID
        return None
    value = int(color)
    return value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF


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
    """按一次虚拟键码（``0x41`` 即 A）：按下 + 抬起，不做组合键。

    合成注入在某些安全策略/会话里会被系统级钩子拦掉，那种情况不是本函数
    能绕的；要「确认键真的生效」请用 :func:`wait.wait_change` 复核界面。
    """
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
