"""探针入口的「拿不到就回 None」口径、clikeable_point 裸零值防御。

依据：WorkBuddy 对 0.2.13 的独立复核建议 ②③（``D:\\DoubaoOut\\workbuddy_review_0213.md``）。
三处曾经漏出去的裸 ``COMError`` 与裸 ``POINT(0,0)`` 都在这里钉住，改回去就会红。
"""

from __future__ import annotations

import pytest

from spycore.uiapp import quick
from spycore.uiapp.element import Element
from spycore.uiapp.errors import (UiaAccessDenied, UiaError, UiaStale,
                                 is_element_gone, is_null_pointer)
from spycore.uiapp.runtime import Runtime


class Hresult(Exception):
    """comtypes.COMError 的最小替身：只带 ``hresult``，够 ``classify`` 用。"""

    def __init__(self, code: int) -> None:
        super().__init__(f'0x{code & 0xFFFFFFFF:08X}')
        self.hresult = code


class FakeUia:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc

    def ElementFromHandle(self, hwnd):          # noqa: N802  照抄 COM 名
        raise self.exc

    def GetFocusedElement(self):                # noqa: N802
        raise self.exc


class FakeRuntime:
    def __init__(self, exc: BaseException) -> None:
        self.uia = FakeUia(exc)


@pytest.fixture
def raising(monkeypatch):
    """把 quick 的线程 Runtime 换成「一调就抛」的假货。"""
    def _raise(exc: BaseException) -> None:
        monkeypatch.setattr(quick, 'thread_runtime', lambda: FakeRuntime(exc))
    return _raise


# --- 判据本身 ---------------------------------------------------------------


@pytest.mark.parametrize('code', [0x80040201, 0x80070490, 0x800706BA, 0x80010108])
def test_is_element_gone_accepts_probe_codes(code):
    assert is_element_gone(Hresult(code))


@pytest.mark.parametrize('code', [0x80070005, 0x80070057, 0x80004005])
def test_is_element_gone_rejects_permission_and_bad_args(code):
    """权限与参数错不是「没有」，不许被探针吞成 None。"""
    assert not is_element_gone(Hresult(code))


def test_is_element_gone_accepts_null_pointer():
    assert is_element_gone(ValueError('NULL COM pointer access'))
    assert is_null_pointer(ValueError('NULL COM pointer access'))


# --- element_from_handle ----------------------------------------------------


@pytest.mark.parametrize('code', [0x80040201, 0x80070490])
def test_element_from_handle_dead_hwnd_returns_none(raising, code):
    raising(Hresult(code))
    assert quick.element_from_handle(99999999) is None


def test_element_from_handle_null_pointer_returns_none(raising):
    raising(ValueError('NULL COM pointer access'))
    assert quick.element_from_handle(12345) is None


def test_element_from_handle_zero_hwnd_is_none_without_com(monkeypatch):
    def _boom():
        raise AssertionError('0 号句柄不该碰 COM')
    monkeypatch.setattr(quick, 'thread_runtime', _boom)
    assert quick.element_from_handle(0) is None


@pytest.mark.parametrize('code, kind', [(0x80070005, UiaAccessDenied),
                                        (0x80070057, UiaError),
                                        (0x80004005, UiaError)])
def test_element_from_handle_translates_other_errors(raising, code, kind):
    raising(Hresult(code))
    with pytest.raises(kind) as info:
        quick.element_from_handle(1)
    assert f'0x{code & 0xFFFFFFFF:08X}' in str(info.value)


# --- focused_element --------------------------------------------------------


def test_focused_element_dead_returns_none(raising):
    raising(Hresult(0x80040201))
    assert quick.focused_element() is None


def test_focused_element_denied_still_raises(raising):
    raising(Hresult(0x80070005))
    with pytest.raises(UiaAccessDenied):
        quick.focused_element()


# --- Element.same -----------------------------------------------------------


class CompareRaising:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc

    def compare_elements(self, a, b):
        raise self.exc


class Peer:
    def __init__(self, raw) -> None:
        self.raw = raw


class LiveRaw:
    """还活着的 raw：读 ProcessId 成功，于是 E_ACCESSDENIED 不会被判成「已失效」。"""

    def GetCurrentPropertyValue(self, prop):     # noqa: N802
        return 1234


def test_same_translates_com_error_to_stale():
    el = Element(CompareRaising(Hresult(0x80040201)), object())
    with pytest.raises(UiaStale) as info:
        el.same(Peer(object()))
    assert '0x80040201' in str(info.value)


def test_same_translates_denied_to_access_denied():
    el = Element(CompareRaising(Hresult(0x80070005)), LiveRaw())
    with pytest.raises(UiaAccessDenied):
        el.same(Peer(LiveRaw()))


def test_same_denied_on_dead_element_becomes_stale():
    """反向探测：元素已经不可达时，权限错要报成失效，调用方才会去重定位。"""
    el = Element(CompareRaising(Hresult(0x80070005)), object())
    with pytest.raises(UiaStale):
        el.same(Peer(object()))


def test_same_none_is_false():
    el = Element(CompareRaising(AssertionError('不该被调用')), object())
    assert el.same(None) is False


# --- clickable_point 的裸零值 ------------------------------------------------


class Point:
    def __init__(self, x: int, y: int) -> None:
        self.x, self.y = x, y


class RawPoint:
    def __init__(self, ret) -> None:
        self.ret = ret

    def GetClickablePoint(self):                # noqa: N802
        return self.ret


class SameRuntime:
    def compare_elements(self, a, b):
        return True


def _clickable(ret):
    return Element(SameRuntime(), RawPoint(ret)).clickable_point()


def test_clickable_point_bare_zero_point_is_none():
    """没有 ok 位的裸 POINT(0,0) 分不清真假，按「拿不到」处理，不许回 (0,0)。"""
    assert _clickable(Point(0, 0)) is None


def test_clickable_point_bare_nonzero_point_passes_through():
    assert _clickable(Point(123, 456)) == (123, 456)


def test_clickable_point_ok_false_is_none():
    assert _clickable((Point(528, 296), 0)) is None


def test_clickable_point_ok_true_passes_through():
    assert _clickable((Point(528, 296), 1)) == (528, 296)


# --- Runtime.compare_elements 的 NULL 分支（WB 对 0.2.15 建议-①）-------------


class CmpUia:
    def __init__(self, ret=None, exc=None) -> None:
        self.ret, self.exc = ret, exc

    def CompareElements(self, a, b):            # noqa: N802
        if self.exc is not None:
            raise self.exc
        return self.ret


def _rt(uia) -> Runtime:
    """绕过 bind()，只塞一个假 IUIAutomation。"""
    rt = Runtime.__new__(Runtime)
    rt._uia = uia
    return rt


def test_compare_elements_null_pointer_is_stale():
    """provider 的指针空了 = 有一方失效，不许回 False 让调用方以为「换了」。"""
    rt = _rt(CmpUia(exc=ValueError('NULL COM pointer access')))
    with pytest.raises(UiaStale) as info:
        rt.compare_elements(object(), object())
    assert 'compare_elements' in str(info.value)


def test_compare_elements_python_none_is_false():
    """Python 层传 None 仍然是 False：那是真的「不是同一个」。"""
    rt = _rt(CmpUia(ret=True))
    assert rt.compare_elements(None, object()) is False
    assert rt.compare_elements(object(), None) is False


def test_compare_elements_does_not_translate_other_errors():
    """Runtime 层只管 NULL 这一条，其余原样上抛，由 Element.same 统一翻译。"""
    rt = _rt(CmpUia(exc=Hresult(0x80070005)))
    with pytest.raises(Hresult):
        rt.compare_elements(object(), object())


def test_compare_elements_true_from_provider():
    assert _rt(CmpUia(ret=1)).compare_elements(object(), object()) is True


def test_same_null_pointer_becomes_stale():
    el = Element(_rt(CmpUia(exc=ValueError('NULL COM pointer access'))), object())
    with pytest.raises(UiaStale):
        el.same(Peer(object()))


# --- quick.window 的异常取舍（WB 对 0.2.15 建议-③）------------------------


class WinRoot:
    def __init__(self, ret=None, exc=None) -> None:
        self.ret, self.exc = ret, exc

    def find_first(self, **kwargs):
        if self.exc is not None:
            raise self.exc
        return self.ret


def _win(monkeypatch, root: WinRoot) -> None:
    monkeypatch.setattr(quick, 'root_element', lambda: root)


def test_window_missing_returns_none(monkeypatch):
    _win(monkeypatch, WinRoot(ret=None))
    assert quick.window('没有这个窗口') is None


def test_window_null_pointer_returns_none(monkeypatch):
    _win(monkeypatch, WinRoot(exc=ValueError('NULL COM pointer access')))
    assert quick.window('x') is None


def test_window_stale_returns_none(monkeypatch):
    _win(monkeypatch, WinRoot(exc=UiaStale('已失效', op='find_first')))
    assert quick.window('x') is None


@pytest.mark.parametrize('code, kind', [(0x80070005, UiaAccessDenied),
                                        (0x80070057, UiaError),
                                        (0x80004005, UiaError)])
def test_window_other_errors_raise(monkeypatch, code, kind):
    """权限/参数错是故障，不许吞成「没有这个窗口」。"""
    _win(monkeypatch, WinRoot(exc=Hresult(code)))
    with pytest.raises(kind) as info:
        quick.window('x')
    assert 'quick.window' in str(info.value)
    assert f'0x{code & 0xFFFFFFFF:08X}' in str(info.value)


def test_window_returns_element_when_found(monkeypatch):
    sentinel = object()
    _win(monkeypatch, WinRoot(ret=sentinel))
    assert quick.window('有') is sentinel
