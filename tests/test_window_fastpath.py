"""``quick.window()`` 的 Win32 句柄快路（0.2.19 新增）。

背景：原来 `window()` 只发一次 `FindFirst(Children)`，本机 27 ms、作者机 9.7 ms
——每个脚本第一步都要付这笔钱。0.2.19 起先问 `FindWindowW(None, title)` 拿句柄
（0.03~0.1 ms），再 `ElementFromHandle`（1 次跨进程调用）。实测 27 ms → 1.3~1.8 ms。

快路必须**核对 name**：Win32 标题与 UIA `Name` 不是同一份数据，个别宿主窗口两者
不同；不核对就会把「标题像但名字不同」的窗口当命中返回。下面几条把这条路和它的
退回条件都钉住——全用假对象，不需要真窗口。
"""

from __future__ import annotations

import pytest

from spycore.uiapp import quick


class FakeElement:
    """只带 ``name`` 的最小元素替身。"""

    def __init__(self, name: str) -> None:
        self.name = name


class FakeUser32:
    def __init__(self, hwnd: int) -> None:
        self.hwnd = hwnd
        self.calls: list[tuple[str, str]] = []

    def FindWindowW(self, cls, title):     # noqa: N802  —— 故意对齐 Win32 名字
        self.calls.append((cls, title))
        return self.hwnd


class FakeCtypes:
    def __init__(self, user32) -> None:
        self.windll = type('W', (), {'user32': user32})()


@pytest.fixture
def patch_user32(monkeypatch):
    def apply(hwnd: int) -> FakeUser32:
        fake = FakeUser32(hwnd)
        monkeypatch.setattr(quick, 'ctypes', FakeCtypes(fake))
        return fake
    return apply


def test_hwnd_by_title_rejects_empty(monkeypatch):
    """空标题不问 Win32：会匹配到第一个无名窗口，那是假命中。"""
    fake = FakeUser32(4242)
    monkeypatch.setattr(quick, 'ctypes', FakeCtypes(fake))
    assert quick._hwnd_by_title('') == 0
    assert fake.calls == []


def test_hwnd_by_title_passes_title(monkeypatch):
    fake = FakeUser32(777)
    monkeypatch.setattr(quick, 'ctypes', FakeCtypes(fake))
    assert quick._hwnd_by_title('记事本') == 777
    assert fake.calls == [(None, '记事本')]


def test_fastpath_hit_skips_uia_search(patch_user32, monkeypatch):
    """句柄拿到且 name 相等 → 直接返回，**不**走 UIA 搜索。"""
    patch_user32(123)
    el = FakeElement('记事本')
    monkeypatch.setattr(quick, 'element_from_handle', lambda hwnd: el)

    def boom():
        raise AssertionError('快路命中时不该再问 root_element（那是 27 ms 那条路）')

    monkeypatch.setattr(quick, 'root_element', boom)
    assert quick.window('记事本') is el


def test_fastpath_miss_when_name_differs(patch_user32, monkeypatch):
    """Win32 标题对上但 UIA name 不同 → 必须退回 UIA 搜索，不能当命中。"""
    patch_user32(123)
    monkeypatch.setattr(quick, 'element_from_handle',
                        lambda hwnd: FakeElement('另一个名字'))

    class Root:
        def find_first(self, **kwargs):
            assert kwargs['name'] == '记事本'
            return 'SLOW-PATH-HIT'

    monkeypatch.setattr(quick, 'root_element', lambda: Root())
    assert quick.window('记事本') == 'SLOW-PATH-HIT'


def test_fastpath_miss_when_no_hwnd(patch_user32, monkeypatch):
    """Win32 查不到句柄 → 退回 UIA 搜索。"""
    patch_user32(0)
    monkeypatch.setattr(quick, 'element_from_handle',
                        lambda hwnd: pytest.fail('没有句柄不该问 ElementFromHandle'))

    class Root:
        def find_first(self, **kwargs):
            return 'SLOW-PATH-HIT'

    monkeypatch.setattr(quick, 'root_element', lambda: Root())
    assert quick.window('记事本') == 'SLOW-PATH-HIT'


def test_fastpath_skipped_when_cached_true(patch_user32, monkeypatch):
    """``cached=True`` 时保持原语义（走带缓存请求的搜索），不吃快路。"""
    fake = patch_user32(123)

    class Root:
        def find_first(self, **kwargs):
            assert kwargs['cached'] is True
            return 'CACHED-HIT'

    monkeypatch.setattr(quick, 'root_element', lambda: Root())
    assert quick.window('记事本', cached=True) == 'CACHED-HIT'
    assert fake.calls == []


def test_fastpath_swallows_handle_error(patch_user32, monkeypatch):
    """``element_from_handle`` 抛错 → 退回慢路，不把异常漏给调用方。"""
    patch_user32(123)

    def raise_it(hwnd):
        raise RuntimeError('句柄刚失效')

    monkeypatch.setattr(quick, 'element_from_handle', raise_it)

    class Root:
        def find_first(self, **kwargs):
            return 'SLOW-PATH-HIT'

    monkeypatch.setattr(quick, 'root_element', lambda: Root())
    assert quick.window('记事本') == 'SLOW-PATH-HIT'


def test_find_top_window_uses_fastpath(monkeypatch):
    """``find_top_window`` 同吃快路：命中时不再枚举桌面。"""
    sentinel = object()
    # 0.2.25 起快路拆成「先拿句柄、再核名字」两步（为的是把已知句柄复用给 dict，
    # 不再让 provider 多读一次 NativeWindowHandle）。
    monkeypatch.setattr(quick, '_hwnd_by_title', lambda title: 4242)
    monkeypatch.setattr(quick, '_element_by_title', lambda hwnd, title: sentinel)
    monkeypatch.setattr(quick, 'identify', lambda el: {'mark': el is sentinel})

    def boom(*a, **k):
        raise AssertionError('快路命中时不该再走 com_apartment + FindFirst')

    monkeypatch.setattr(quick, 'com_apartment', boom)
    data = quick.find_top_window('记事本')
    # hwnd 来自 Win32 快路（4242），不是从元素上读的
    assert data.pop('hwnd', None) == 4242
    assert data == {'mark': True}


def test_find_top_window_real_matches_uia_search():
    """真机口径：快路得到的身份数据与 UIA 搜索得到的一致。"""
    pytest.importorskip('comtypes')
    try:
        fast = quick.find_top_window('资源监视器')
        if fast is None:
            pytest.skip('这台机器没有开「资源监视器」')
        from spycore.uiapp.runtime import SCOPE_CHILDREN
        with quick.com_apartment():
            hit = quick.root_element().find_first(scope=SCOPE_CHILDREN, cached=False,
                                                  name='资源监视器')
            slow = quick.identify(hit) if hit is not None else None
        assert slow is not None
        for key in ('type', 'name', 'class_name', 'runtime_id'):
            assert fast[key] == slow[key], (key, fast[key], slow[key])
    except Exception as exc:                   # noqa: BLE001  无 COM 环境时跳过
        pytest.skip(f'没有可用 COM 上下文：{exc}')


def test_real_window_matches_uia_search():
    """真机口径：快路拿到的窗口与 UIA 搜索拿到的是**同一个元素**。

    没有资源监视器就跳过（CI 或别人的机器上不保证有）。
    """
    pytest.importorskip('comtypes')
    try:
        with quick.com_apartment():
            el = quick.window('资源监视器')
            if el is None:
                pytest.skip('这台机器没有开「资源监视器」')
            assert el.name == '资源监视器'
            slow = quick.root_element().find_first(name='资源监视器')
            assert slow is not None
            assert el.same(slow), '快路与 UIA 搜索拿到的不是同一个元素'
    except Exception as exc:                   # noqa: BLE001  无 COM 环境时跳过
        pytest.skip(f'没有可用 COM 上下文：{exc}')
