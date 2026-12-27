"""UIA 访问层的异常分类。

为什么要自己分：comtypes 抛上来的都是 ``COMError``，``hresult`` 三位数字一把抓，
调用方没法区分「元素没了」和「权限不够」。这里按 HRESULT 一次映射成有语义的类型，
异常消息里带上操作、目标摘要和 hresult 十六进制，排查时不用再去猜是哪一步。
"""

from __future__ import annotations




__all__ = [
    'UiaAccessDenied',
    'UiaCancelled',
    'UiaError',
    'UiaNotFound',
    'UiaPatternUnsupported',
    'UiaStale',
    'UiaTargetGone',
    'UiaTimeout',
    'UiaWrongThread',
    'classify',
    'is_element_gone',
    'is_invalid_arg',
    'is_no_clickable_point',
    'is_null_pointer',
    'is_stale',
]

class UiaError(Exception):
    """所有 UIA 层异常的基类。``hresult`` 为 None 表示不是 COM 抛出来的。"""

    def __init__(self, message: str, *, hresult: int | None = None, op: str = '') -> None:
        self.hresult = hresult
        self.op = op
        prefix = f'[{op}] ' if op else ''
        suffix = f' (hresult=0x{hresult:08X})' if hresult is not None else ''
        super().__init__(f'{prefix}{message}{suffix}')


class UiaTimeout(UiaError):
    """等待或调用超过预算。可重试。"""


class UiaNotFound(UiaError):
    """按条件查不到元素。多数情况下是正常的业务结果，不是故障。"""


class UiaStale(UiaError):
    """元素句柄已失效（界面重建、列表刷新）。需要按定位链重新解析。"""


class UiaPatternUnsupported(UiaError):
    """目标控件不支持该 Pattern。属于能力边界，不要重试。"""


class UiaAccessDenied(UiaError):
    """权限不足：UIPI 隔离、受保护进程、管理员窗口。不要尝试绕过。"""


class UiaTargetGone(UiaError):
    """目标进程已退出或 RPC 断开。"""


class UiaCancelled(UiaError):
    """调用方取消。"""


class UiaWrongThread(UiaError):
    """Element 在非创建线程上被使用（``SPYCORE_STRICT_THREAD=1`` 时才抛）。

    UIA 元素绑在 COM apartment 上，跨线程靠隐式 marshaling 有时能跑通但不是
    契约。默认只给一条 RuntimeWarning；要把它变成硬错误就设环境变量。
    """


#: HRESULT -> 异常类型。只收实测会遇到的，不臆造。
_HRESULT_MAP = {
    0x80070005: UiaAccessDenied,            # E_ACCESSDENIED
    0x80040200: UiaPatternUnsupported,      # UIA_E_ELEMENTNOTENABLED
    0x80040201: UiaStale,                   # UIA_E_ELEMENTNOTAVAILABLE
    0x80040202: UiaError,                   # UIA_E_NOCLICKABLEPOINT（点击点不可用）
    0x80040203: UiaPatternUnsupported,      # UIA_E_PROXYASSEMBLYNOTLOADED
    0x80040204: UiaPatternUnsupported,      # UIA_E_NOTSUPPORTED
    0x80131505: UiaTimeout,                 # COR_E_TIMEOUT
    0x800706BA: UiaTargetGone,              # RPC_S_SERVER_UNAVAILABLE
    0x80010108: UiaTargetGone,              # RPC_E_DISCONNECTED
    0x80004005: UiaError,                   # E_FAIL
}

#: HRESULT -> 中文说明，抛异常时直接带上，省一次查表。
_HRESULT_HINT = {
    0x80070005: '权限不足或被 UIPI 拦截',
    0x80040200: '控件当前不可用',
    0x80040201: '元素已失效，需要重新定位',
    0x80040202: '没有可点击的点',
    0x80040203: '目标进程未加载 UIA 代理',
    0x80040204: '该控件不支持此 Pattern',
    0x80131505: 'UIA 调用超时',
    0x800706BA: '目标进程的 RPC 通道断开',
    0x80010108: 'COM 连接已断开，目标可能已退出',
    0x80004005: '目标程序内部失败',
}


def _hresult_of(exc: BaseException) -> int | None:
    """从 comtypes.COMError / OSError 里取有符号 hresult，统一成无符号整数。"""
    value = getattr(exc, 'hresult', None)
    if value is None and exc.args and isinstance(exc.args[0], int):
        value = exc.args[0]
    if value is None:
        return None
    return value & 0xFFFFFFFF


def classify(exc: BaseException, *, op: str = '', detail: str = '') -> UiaError:
    """把底层异常翻译成本层异常。已经是本层异常的原样返回。"""
    if isinstance(exc, UiaError):
        return exc
    code = _hresult_of(exc)
    if code is None:
        return UiaError(f'{detail or exc}', op=op)
    kind = _HRESULT_MAP.get(code, UiaError)
    hint = _HRESULT_HINT.get(code, str(exc))
    return kind(f'{detail or hint}', hresult=code, op=op)


def is_no_clickable_point(exc: BaseException) -> bool:
    """这个异常是不是「拿不到可点击的点」——询问型探针应当据此回 ``None``。

    两条 HRESULT 都算，实测来源（本机真机，2026-12-26）：

    * ``0x80040202`` ``UIA_E_NOCLICKABLEPOINT``：provider 明确说没有可点位置
      （离屏控件、虚拟化列表项）。
    * ``0x80040201`` ``UIA_E_ELEMENTNOTAVAILABLE``：问的是**窗口元素本身**
      时 resource monitor 的 provider 就回这条（``clickable_point()`` 原样抛成
      ``UiaStale``，与「拿不到返回 None」的契约打架，干净 venv 冒烟抓到的）。

    注意这条判据只给 ``Element.clickable_point`` 用：同一条 HRESULT 在
    ``name`` / ``rect`` 那些读属性的路径上仍按「元素已失效」抛 ``UiaStale``，
    不许拿它把失效探测吞成正常值。
    """
    code = _hresult_of(exc)
    return code in (0x80040201, 0x80040202)


def is_null_pointer(exc: BaseException) -> bool:
    """comtypes 把「NULL 指针」当 ValueError 抛，而不是返回 None。

    实测来源：WinForms 控件上 ``FindFirst`` 没有命中时、``GetCurrentPattern``
    要的 Pattern 不存在时，都会抛 ``ValueError('NULL COM pointer access')``。
    对这两种情况，正确语义分别是「没找到」和「不支持」，不该当异常往上抛。

    判据只认 comtypes 那一条固定消息（前缀匹配），不做宽泛子串匹配：把
    ``'xxx NULL COM pointer is deprecated'`` 这种无关文案也当 NULL 重试，等
    于给正常的失败路径白加三趟往返（第三方复核 2026-12-26 的建议-3）。
    """
    return (isinstance(exc, ValueError)
            and str(exc).strip().startswith('NULL COM pointer access'))


def is_invalid_arg(exc: BaseException) -> bool:
    """``E_INVALIDARG (0x80070057)`` —— provider 说「这个参数不对」。

    两种完全不同的来源，必须分开看：

    * **真不支持**：读一个 provider 没有的属性、给不认识的 Pattern id，
      重试多少次都一样，属于正常失败路径。
    * **并发竞态**：多线程同时向桌面根 provider 要属性时，它偶尔回这条
      （WorkBuddy 独立测试 0.2.31 的 H02：``warmup()`` 后 4 线程读桌面根
      ``ControlType`` 偶发 ``UiaError(0x80070057)``，12 次里 1~6 次）。同一次
      调用紧接着再要一遍通常就成功 —— 这是瞬时的，不是语义错误。

    所以这条判据只用来触发**有界重试**（见 ``Element._read_live``），
    不许拿它把失败改写成正常值。
    """
    return _hresult_of(exc) == -2147024809 or _hresult_of(exc) == 0x80070057


def is_element_gone(exc: BaseException) -> bool:
    """**探针型**入口用：这个元素/句柄已经拿不到了，应当回 ``None`` 而不是抛。

    「探针」指 ``quick.element_from_handle`` / ``quick.focused_element`` /
    ``Element.clickable_point`` 这类**询问**语义的入口：问「有没有」时，
    「没有」不是异常。

    收的 HRESULT（都是实测来源，不臆造）：

    * ``0x80040201`` ``UIA_E_ELEMENTNOTAVAILABLE``：非法句柄（如 ``99999999``）、
      已关闭窗口的旧句柄、刚被销毁的控件。
    * ``0x80070490`` ``ERROR_ELEMENT_NOT_FOUND``：句柄不属于任何窗口。
    * ``0x800706BA`` / ``0x80010108``：目标进程已退出、RPC 断开——对探针来说
      等价于「没有了」。

    **不收** ``0x80070005``（权限）：那是真问题，必须让调用方看见；也不收
    ``0x80070057``（参数错）：那是调用方的 bug，静默成 ``None`` 只会把 bug 藏起来。
    （第三方复核 2026-12-26 建议-②：这三个入口以前把裸 ``COMError`` 直接抛给调用方，
    与 docstring 写的「失效返回 None」不符。）
    """
    if is_null_pointer(exc):
        return True
    return _hresult_of(exc) in (0x80040201, 0x80070490, 0x800706BA, 0x80010108)


def is_stale(exc: BaseException) -> bool:
    """元素在遍历途中失效：列表刷新、界面重建、provider 换了底层元素。

    资源监视器（``WdcWindow``）是极端例子——它每秒重画，缓存快照还没读完
    就过期，实时的 ``Current*`` 也会回 ``0x80040201``。这不是故障，是它的常态。
    """
    return isinstance(exc, UiaStale)
