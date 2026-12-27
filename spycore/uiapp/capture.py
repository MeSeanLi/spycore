"""截图与取色：GDI 的最小实现，**不依赖 Pillow**。

为什么要有这一层
----------------
老包没有截图能力，RPA 侧只能自己 ``pyautogui``/``PIL.ImageGrab`` 再装一堆依赖。
而「留证据」「取色判断控件画成什么样」「按图找位置」是自动化里很常用的一步，
所以这里给一份只依赖 ctypes 的实现：

- :func:`grab`       —— 截屏幕上的一块矩形（默认整块虚拟桌面）
- :func:`grab_window` —— 截一个窗口（``PrintWindow``，被遮住也能拿到内容）
- :func:`save_bmp` / :func:`bmp_bytes` —— 存 24 位 BMP（无压缩、无外部库）
- :class:`Shot`      —— 结果对象：``width`` / ``height`` / :meth:`Shot.pixel`
- :class:`Template` / :func:`find_image` —— **按图找点**（容差模板匹配，同样不依赖 Pillow）

口径
----
- 坐标一律**物理屏幕像素**，与 ``Element.rect`` / ``input.click`` 同一套；
- 像素按 **RGB** 给（不是 GDI 原生的 BGRA），``Shot.pixel`` 返回 ``(r, g, b)``；
- 只做 32 位色深、不做缩放、不做透明通道 —— 够用且不会悄悄改变颜色。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from .screen import physical_coords

user32 = ctypes.WinDLL('user32', use_last_error=True)
gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)

SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
BI_RGB = 0
PW_RENDERFULLCONTENT = 0x00000002
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

#: ``PrintWindow`` 在部分老系统/某些 Electron 窗口上会失败，这类错误码按「拿不到」处理。
_ERROR_ACCESS_DENIED = 5





__all__ = [
    'Match',
    'Shot',
    'Template',
    'bmp_bytes',
    'find_anywhere',
    'find_anywhere_center',
    'find_image',
    'find_image_center',
    'grab',
    'grab_window',
    'save_bmp',
    'virtual_screen',
]

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG),
                ('biHeight', wintypes.LONG), ('biPlanes', wintypes.WORD),
                ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', wintypes.LONG),
                ('biYPelsPerMeter', wintypes.LONG), ('biClrUsed', wintypes.DWORD),
                ('biClrImportant', wintypes.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [('bmiHeader', BITMAPINFOHEADER), ('bmiColors', wintypes.DWORD * 3)]


#: 句柄类型。**必须显式声明**：ctypes 默认把返回值当 ``c_int``，64 位下 HDC/HBITMAP
#: 会被截成 32 位，拿到的是个非法句柄，后面 BitBlt/GetDIBits 全失败而且报错很含糊
#: （"句柄无效"而不是"你截断了指针"）。这是这类 ctypes 代码最常见的坑。
HDC = wintypes.HANDLE
HBITMAP = wintypes.HANDLE
HGDIOBJ = wintypes.HANDLE

user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.PrintWindow.argtypes = [wintypes.HWND, HDC, wintypes.UINT]
user32.PrintWindow.restype = wintypes.BOOL

gdi32.CreateCompatibleDC.argtypes = [HDC]
gdi32.CreateCompatibleDC.restype = HDC
gdi32.CreateCompatibleBitmap.argtypes = [HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = HBITMAP
gdi32.SelectObject.argtypes = [HDC, HGDIOBJ]
gdi32.SelectObject.restype = HGDIOBJ
gdi32.DeleteObject.argtypes = [HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.DeleteDC.argtypes = [HDC]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.BitBlt.argtypes = [HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
gdi32.BitBlt.restype = wintypes.BOOL
gdi32.GetDIBits.argtypes = [HDC, HBITMAP, wintypes.UINT, wintypes.UINT,
                            ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT]
gdi32.GetDIBits.restype = ctypes.c_int


class Shot:
    """一张截下来的图：宽高 + **BGRA** 原始字节（顶行在前）。

    对外只承诺 ``width`` / ``height`` / :meth:`pixel` / :meth:`color_at` /
    :meth:`to_rgb` 与两个保存方法。
    ``bgra`` 是内部缓冲（GDI 原生顺序），要 RGB 用 :meth:`rgb_at` 或 ``to_rgb()``。
    """

    __slots__ = ('width', 'height', 'left', 'top', 'bgra')

    def __init__(self, width: int, height: int, bgra: bytes,
                 left: int = 0, top: int = 0):
        self.width = int(width)
        self.height = int(height)
        self.left = int(left)
        self.top = int(top)
        self.bgra = bytes(bgra)
        expected = self.width * self.height * 4
        if len(self.bgra) != expected:
            raise ValueError(f'像素缓冲长度不对：{len(self.bgra)} != {expected}')

    # ------------------------------------------------------------------ 读
    def pixel(self, x: int, y: int) -> tuple[int, int, int]:
        """读**图内**相对坐标的颜色 ``(r, g, b)``；越界抛 ``IndexError``。"""
        x = int(x)
        y = int(y)
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise IndexError(f'({x},{y}) 超出 {self.width}x{self.height}')
        offset = (y * self.width + x) * 4
        blue, green, red = self.bgra[offset], self.bgra[offset + 1], self.bgra[offset + 2]
        return red, green, blue

    def color_at(self, x: int, y: int) -> tuple[int, int, int]:
        """读**屏幕**坐标的颜色（会把 ``left/top`` 偏移算进去）。"""
        return self.pixel(int(x) - self.left, int(y) - self.top)

    def to_rgb(self) -> bytes:
        """转成紧凑 RGB 字节（每像素 3 字节，顶行在前）——喂给别的图像库用。"""
        out = bytearray(self.width * self.height * 3)
        src = self.bgra
        out[0::3] = src[2::4]
        out[1::3] = src[1::4]
        out[2::3] = src[0::4]
        return bytes(out)

    def __repr__(self) -> str:
        return (f'Shot({self.width}x{self.height} at {self.left},{self.top}, '
                f'{len(self.bgra)} B)')

    def crop(self, rect) -> 'Shot':
        """抠一块出来（``rect`` 用**屏幕坐标**，与 :func:`grab` 同口径）。"""
        left, top, right, bottom = (int(v) for v in rect)
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0:
            raise ValueError(f'裁剪矩形无效：{rect!r}')
        left, top = left - self.left, top - self.top
        if left < 0 or top < 0 or left + width > self.width or top + height > self.height:
            raise ValueError(f'裁剪矩形 {rect!r} 超出 {self!r}')
        rows = []
        for row in range(height):
            start = ((top + row) * self.width + left) * 4
            rows.append(self.bgra[start:start + width * 4])
        return Shot(width, height, b''.join(rows), self.left + left, self.top + top)

    # ------------------------------------------------------------------ 存
    def save(self, path: str) -> int:
        return save_bmp(self, path)


# ---------------------------------------------------------------------- 截屏


def virtual_screen() -> tuple[int, int, int, int]:
    """虚拟屏幕矩形 ``(left, top, width, height)``（物理像素）。

    ``GetSystemMetrics`` 也受线程 DPI 感知影响：不感知的线程在 125% 下会拿到
    逻辑值（1920×1080 的屏报 1536×864），和 ``rect`` / 截图对不上。所以这里也钉一次。
    """
    with physical_coords():
        left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        width = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN) or 1
        height = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN) or 1
    return left, top, width, height


def _capture(width: int, height: int, draw) -> bytes:
    """建一张 32 位 DIB、交给 ``draw(mem_dc)`` 画，再读回 BGRA。"""
    screen_dc = user32.GetDC(None)
    if not screen_dc:
        raise OSError('GetDC 失败')
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
    previous = gdi32.SelectObject(mem_dc, bitmap)
    try:
        draw(mem_dc)
        info = BITMAPINFO()
        info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height        # 负值 = 顶行在前，省一次翻转
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = BI_RGB
        buffer = ctypes.create_string_buffer(width * height * 4)
        if not gdi32.GetDIBits(mem_dc, bitmap, 0, height, buffer, ctypes.byref(info),
                               DIB_RGB_COLORS):
            raise OSError('GetDIBits 失败')
        return buffer.raw
    finally:
        gdi32.SelectObject(mem_dc, previous)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)


def grab(rect=None) -> Shot:
    """截屏幕上的一块：``rect=(left, top, right, bottom)``，默认整块虚拟桌面。

    宽或高为 0 / 负 / 越界时抛 ``ValueError`` —— 静默返回一张空图会让上层以为
    「这块是黑的」，排查时会走很远。
    """
    if rect is None:
        rect = virtual_screen()
    left, top, right, bottom = (int(v) for v in rect)
    width, height = right - left, bottom - top
    if width <= 0 or height <= 0:
        raise ValueError(f'截图矩形无效：{rect!r}')
    def draw(dc):
        # BitBlt 收物理像素；不感知 DPI 的线程在非 100% 缩放下会被虚拟化，
        # 截出来的是逻辑区域（内容缩小）。这一段临时钉 per-monitor DPI。
        with physical_coords():
            screen_dc = user32.GetDC(None)
            if not screen_dc:
                raise OSError('GetDC 失败')
            try:
                if not gdi32.BitBlt(dc, 0, 0, width, height, screen_dc, left, top, SRCCOPY):
                    raise OSError(ctypes.get_last_error() or 0, 'BitBlt 失败')
            finally:
                user32.ReleaseDC(None, screen_dc)

    bgra = _capture(width, height, draw)
    return Shot(width, height, bgra, left, top)


def grab_window(element_or_handle) -> Shot:
    """截一个窗口（``PrintWindow`` + ``PW_RENDERFULLCONTENT``）：被遮住也能拿到内容。

    传 ``Element`` 或 HWND 都行。窗口被最小化时部分程序会返回全黑（provider 自己
    不画），这时先 ``ShowWindow(hwnd, SW_RESTORE)`` 再截 —— 本函数**不**替你还原
    窗口，因为那会改变用户桌面状态。
    """
    hwnd = getattr(element_or_handle, 'native_window_handle', None)
    if not hwnd:
        hwnd = int(element_or_handle)
    if not hwnd:
        raise ValueError('拿不到窗口句柄')
    rect = wintypes.RECT()
    # GetWindowRect 同样吃线程 DPI 感知：不钉的话 125% 下矩形的宽高是逻辑值
    # （420×220），而 Element.rect 给的是物理值（525×275），两者对不上。
    with physical_coords():
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            raise OSError(f'GetWindowRect 失败（hwnd={hwnd}）')
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0:
        raise ValueError(f'窗口尺寸无效：{width}x{height}（最小化？hwnd={hwnd}）')

    def draw(dc):
        with physical_coords():
            if not user32.PrintWindow(hwnd, dc, PW_RENDERFULLCONTENT):
                error = ctypes.get_last_error() or _ERROR_ACCESS_DENIED
                raise OSError(error, f'PrintWindow 失败（hwnd={hwnd}）')

    bgra = _capture(width, height, draw)
    return Shot(width, height, bgra, rect.left, rect.top)


# ---------------------------------------------------------------------- BMP 存盘


def bmp_bytes(shot: Shot) -> bytes:
    """把 :class:`Shot` 编成 24 位 BMP 字节（每行按 4 字节对齐）。

    为什么是 BMP 不是 PNG：PNG 要 zlib 之外的一堆细节，BMP 三十行就能写完，
    而且 Windows 自带看图器直接能开 —— 交付「留证据」这一件事够用。要 PNG
    请在外面用 Pillow 转，本包不把 Pillow 变成依赖。
    """
    width, height = shot.width, shot.height
    row_stride = (width * 3 + 3) & ~3
    pixel_bytes = row_stride * height
    header = bytearray(54)
    header[0:2] = b'BM'
    total = 54 + pixel_bytes
    header[2:6] = total.to_bytes(4, 'little')
    header[10:14] = (54).to_bytes(4, 'little')            # 像素数据偏移
    header[14:18] = (40).to_bytes(4, 'little')            # BITMAPINFOHEADER 大小
    header[18:22] = width.to_bytes(4, 'little', signed=True)
    header[22:26] = height.to_bytes(4, 'little', signed=True)   # 正值 = 底行在前
    header[26:28] = (1).to_bytes(2, 'little')             # planes
    header[28:30] = (24).to_bytes(2, 'little')            # 位深
    header[34:38] = pixel_bytes.to_bytes(4, 'little')
    body = bytearray(pixel_bytes)
    pad = row_stride - width * 3
    src = shot.bgra
    for row in range(height):
        src_row = (height - 1 - row) * width * 4       # BMP 底行在前
        dst_row = row * row_stride
        line = src[src_row:src_row + width * 4]
        body[dst_row:dst_row + width * 3:3] = line[0::4]        # B
        body[dst_row + 1:dst_row + width * 3:3] = line[1::4]    # G
        body[dst_row + 2:dst_row + width * 3:3] = line[2::4]    # R
        for index in range(pad):
            body[dst_row + width * 3 + index] = 0
    return bytes(header) + bytes(body)


def save_bmp(shot: Shot, path: str) -> int:
    """存成 BMP，返回写入字节数。"""
    data = bmp_bytes(shot)
    with open(path, 'wb') as handle:
        handle.write(data)
    return len(data)


# ---------------------------------------------------------------------- 按图找点
#
# 为什么自己做：RPA 里「按图找位置」是最常用的一步（图标、图片按钮、Canvas 里画的
# 东西，UIA 一个都拿不到）。Pillow + opencv 能算，但那两样加起来几十 MB，为一个
# 「在泥里找这块图」不值当。这里用纯 Python 干同一件事，算法就是最朴素的容差模板
# 匹配：逐像素比 BGR，差值超过 tolerance 就算不匹配；命中面足够大才算找到。
#
# 代价说清楚：纯 Python 比 OpenCV 慢一个量级（实测见 bench/template_probe.py）。
# 所以接口留了 step（跳步粗搜）和 region（只搜一块），默认不铺满整屏。


class Match:
    """一次命中的结果：屏幕坐标 + 相似度。"""

    __slots__ = ('left', 'top', 'width', 'height', 'score')

    def __init__(self, left: int, top: int, width: int, height: int, score: float) -> None:
        self.left = int(left)
        self.top = int(top)
        self.width = int(width)
        self.height = int(height)
        self.score = float(score)

    @property
    def center(self) -> tuple[int, int]:
        """命中区域的中心（**屏幕坐标**，可直接喂给 ``input.click``）。"""
        return self.left + self.width // 2, self.top + self.height // 2

    def __repr__(self) -> str:
        return (f'Match({self.width}x{self.height} at {self.left},{self.top}, '
                f'score={self.score:.3f})')


class Template:
    """要找的那块图：宽高 + BGRA 字节（与 :class:`Shot` 同一套口径）。

    来源三种：截出来的 :class:`Shot` 一块、自家写的 BMP 文件、已有的 BGRA 缓冲。
    """

    __slots__ = ('width', 'height', 'bgra')

    def __init__(self, width: int, height: int, bgra: bytes) -> None:
        self.width = int(width)
        self.height = int(height)
        self.bgra = bytes(bgra)
        expected = self.width * self.height * 4
        if len(self.bgra) != expected:
            raise ValueError(f'模板像素长度不对：{len(self.bgra)} != {expected}')
        if self.width <= 0 or self.height <= 0:
            raise ValueError(f'模板尺寸无效：{self.width}x{self.height}')

    @classmethod
    def from_shot(cls, shot: Shot, rect=None) -> 'Template':
        """从一张截图里抠一块当模板。``rect`` 是**屏幕坐标**，默认整张图。"""
        if rect is None:
            return cls(shot.width, shot.height, shot.bgra)
        left, top, right, bottom = (int(v) for v in rect)
        width, height = right - left, bottom - top
        left, top = left - shot.left, top - shot.top
        if width <= 0 or height <= 0:
            raise ValueError(f'模板矩形无效：{rect!r}')
        if left < 0 or top < 0 or left + width > shot.width or top + height > shot.height:
            raise ValueError(f'模板矩形 {rect!r} 超出截图范围 {shot!r}')
        rows = []
        for row in range(height):
            start = ((top + row) * shot.width + left) * 4
            rows.append(shot.bgra[start:start + width * 4])
        return cls(width, height, b''.join(rows))

    @classmethod
    def from_bytes(cls, width: int, height: int, bgra: bytes) -> 'Template':
        return cls(width, height, bgra)

    @classmethod
    def from_bmp(cls, path: str) -> 'Template':
        """读自家 :func:`save_bmp` 写出来的 BMP（24/32 位、上下行都认）。"""
        with open(path, 'rb') as handle:
            data = handle.read()
        if len(data) < 54 or data[0:2] != b'BM':
            raise ValueError(f'不是 BMP：{path}')
        offset = int.from_bytes(data[10:14], 'little')
        header_size = int.from_bytes(data[14:18], 'little')
        width = int.from_bytes(data[18:22], 'little', signed=True)
        height = int.from_bytes(data[22:26], 'little', signed=True)
        bits = int.from_bytes(data[28:30], 'little')
        if header_size < 40 or bits not in (24, 32) or width <= 0:
            raise ValueError(f'只认 24/32 位 BMP：{path}（header={header_size}, bits={bits}）')
        top_down = height < 0
        height = abs(height)
        stride = ((width * bits + 31) // 32) * 4
        step = bits // 8
        out = bytearray(width * height * 4)
        for row in range(height):
            src_row = row if top_down else height - 1 - row
            start = offset + src_row * stride
            line = data[start:start + width * step]
            dst = row * width * 4
            out[dst:dst + width * 4:4] = line[0::step]
            out[dst + 1:dst + width * 4:4] = line[1::step]
            out[dst + 2:dst + width * 4:4] = line[2::step]
            if step == 3:
                out[dst + 3:dst + width * 4:4] = b'\xff' * width
        return cls(width, height, bytes(out))

    def to_shot(self, left: int = 0, top: int = 0) -> Shot:
        """转回一张 :class:`Shot`（存盘、取色、再当模板都行）。"""
        return Shot(self.width, self.height, self.bgra, left, top)

    def __repr__(self) -> str:
        return f'Template({self.width}x{self.height})'


def _anchor_offsets(width: int, height: int, count: int = 12):
    """挑几个「先比这一格」的锚点（相对模板左上角，单位：像素）。"""
    if width <= 0 or height <= 0:
        return []
    xs = sorted({0, width // 2, width - 1} | {width * i // 4 for i in range(1, 4)})
    ys = sorted({0, height // 2, height - 1} | {height * i // 4 for i in range(1, 4)})
    picks = []
    for y in ys:
        for x in xs:
            picks.append((x, y))
    if len(picks) <= count:
        return picks
    step = max(1, len(picks) // count)
    return picks[::step][:count]


def find_image(template, *, region=None, shot: Shot | None = None,
               tolerance: int = 12, min_score: float = 0.85,
               max_results: int = 1, step: int = 1,
               max_candidates: int = 64) -> list[Match]:
    """在屏幕（或给定的 :class:`Shot`）里找模板，返回命中的 :class:`Match` 列表。

    - ``tolerance``：单通道允许的差值（0~255）。截图有抗锯齿/主题差异时给 10~20；
      要精确比对给 0~2。**这是绝对容差**，不是百分比。
    - ``min_score``：命中面足够大的门槛（``1 - 平均差/255``）。默认 0.85，
      即平均每通道差不超过约 38。
    - ``step``：跳步粗搜（1 = 逐像素）。大区域先用 2~4 粗搜，再在候选附近细搜。
    - ``region``：只搜这块屏幕矩形 ``(left, top, right, bottom)``。
    - ``max_results``：最多回几个（按分数降序，互相重叠的只留最好的那个）。
    - ``max_candidates``：扫描顺序上最多收几个候选就收手（默认 64）。
      这让最坏耗时有上界；要「全局最优」把 ``step`` 调小而不是把它调大。

    返回空列表表示没找到 —— **不抛异常**：找不到是常态（用户换主题、窗口没开）。
    """
    if isinstance(template, str):
        template = Template.from_bmp(template)
    if not isinstance(template, Template):
        raise TypeError(f'template 要 Template / BMP 路径，不是 {type(template).__name__}')
    if tolerance < 0 or tolerance > 255:
        raise ValueError(f'tolerance 超出 0~255：{tolerance!r}')
    step = max(1, int(step))
    if shot is None:
        shot = grab(region)
    elif region is not None:
        raise ValueError('shot 与 region 只能给一个（region 由 grab 用）')

    tw, th = template.width, template.height
    if tw > shot.width or th > shot.height:
        return []

    hay = shot.bgra
    stride = shot.width * 4
    tpl = template.bgra
    anchors = [(x, y, (y * tw + x) * 4) for x, y in _anchor_offsets(tw, th)]
    max_delta = tolerance
    # 锚点先用最靠前的 4 个筛：绝大多数位置在第一个锚点就被排除。
    first_anchors = anchors[:4]

    matches: list[Match] = []
    limit_y = shot.height - th
    limit_x = shot.width - tw
    for y in range(0, limit_y + 1, step):
        row_base = y * stride
        for x in range(0, limit_x + 1, step):
            base = row_base + x * 4
            ok = True
            for ax, ay, off in first_anchors:
                index = base + ay * stride + ax * 4
                if (abs(hay[index] - tpl[off]) > max_delta
                        or abs(hay[index + 1] - tpl[off + 1]) > max_delta
                        or abs(hay[index + 2] - tpl[off + 2]) > max_delta):
                    ok = False
                    break
            if not ok:
                continue
            total = 0
            pixel_count = 0
            bad = False
            for ty in range(th):
                index = base + ty * stride
                tindex = ty * tw * 4
                for tx in range(tw):
                    diff_b = hay[index] - tpl[tindex]
                    if diff_b > max_delta or diff_b < -max_delta:
                        bad = True
                        break
                    diff_g = hay[index + 1] - tpl[tindex + 1]
                    if diff_g > max_delta or diff_g < -max_delta:
                        bad = True
                        break
                    diff_r = hay[index + 2] - tpl[tindex + 2]
                    if diff_r > max_delta or diff_r < -max_delta:
                        bad = True
                        break
                    total += abs(diff_b) + abs(diff_g) + abs(diff_r)
                    pixel_count += 1
                    index += 4
                    tindex += 4
                if bad:
                    break
            if bad or not pixel_count:
                continue
            score = 1.0 - (total / (pixel_count * 3)) / 255.0
            if score < min_score:
                continue
            matches.append(Match(shot.left + x, shot.top + y, tw, th, score))
            if len(matches) >= max(max_candidates, max_results):
                break
        if len(matches) >= max(max_candidates, max_results):
            break

    if not matches:
        return []
    matches.sort(key=lambda item: item.score, reverse=True)
    picked: list[Match] = []
    for item in matches:
        clash = False
        for chosen in picked:
            if (abs(item.left - chosen.left) < tw // 2 + 1
                    and abs(item.top - chosen.top) < th // 2 + 1):
                clash = True
                break
        if clash:
            continue
        picked.append(item)
        if len(picked) >= max(1, int(max_results)):
            break
    return picked


def find_image_center(template, **kwargs) -> tuple[int, int] | None:
    """只要命中中心：找到返回 ``(x, y)``，没找到 ``None``。"""
    found = find_image(template, **kwargs)
    return found[0].center if found else None


def find_anywhere(template, *, region=None, tolerance: int = 12, min_score: float = 0.9,
                  step: int = 1, max_results: int = 1) -> list[Match]:
    """``find_image`` 的「先截图再找」版本：不给 shot，直接抓 ``region``。

    存在的意义只有一个：把「整屏逐像素要多久」摆在文档里，而不是让调用方猜。
    实测（``bench/template_probe.py``，双屏 3840x1080、模板 160x32）：窗口 420x220
    约 16 ms，整屏 3840x1080 逐像素约 1.05 s（step=4 约 69 ms，但只对齐整数倍）。
    所以**优先给 region**，别默认整屏。

    ``step>1`` 只在模板恰好落在整数倍位置上才命中（差 1 像素整块就对不上），
    它适合「先粗筛看看有没有」而不是要精确坐标。
    """
    return find_image(template, region=region, tolerance=tolerance,
                      min_score=min_score, step=step, max_results=max_results)


def find_anywhere_center(template, **kwargs) -> tuple[int, int] | None:
    """``find_anywhere`` 的简化版：只要命中中心。"""
    found = find_anywhere(template, **kwargs)
    return found[0].center if found else None
