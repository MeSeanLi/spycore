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

    # ------------------------------------------------------------------ 存
    def save(self, path: str) -> int:
        return save_bmp(self, path)


# ---------------------------------------------------------------------- 截屏


def virtual_screen() -> tuple[int, int, int, int]:
    """虚拟屏幕矩形 ``(left, top, width, height)``。"""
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
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise OSError(f'GetWindowRect 失败（hwnd={hwnd}）')
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0:
        raise ValueError(f'窗口尺寸无效：{width}x{height}（最小化？hwnd={hwnd}）')

    def draw(dc):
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
