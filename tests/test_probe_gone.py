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
