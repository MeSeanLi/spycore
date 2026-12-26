"""find_all / find_first 的 depth 参数（0.2.20）：纯假对象，不碰 COM。

要钉住的语义：
1. depth=1 换成 provider 原生 Children 范围，**不做**父链裁剪；
2. depth>=2 仍发 Descendants，按父链裁剪，超出层数的命中丢掉；
3. 非法 depth 在碰 runtime 之前就抛 ValueError（不许先发一次真查找再报错）；
4. 不传 depth 时 scope 默认值不变（老调用零影响）。
"""
import pytest

from spycore.uiapp.element import Element
from spycore.uiapp.errors import UiaError
from spycore.uiapp.runtime import SCOPE_CHILDREN, SCOPE_DESCENDANTS

SELF = object()          # parents 表里表示「这个元素自己的 raw」


class FakeArray:
    def __init__(self, items):
        self._items = list(items)

    @property
    def Length(self):
        return len(self._items)

    def GetElement(self, index):
        return self._items[index]


class FakeWalker:
    def __init__(self, parents):
        self.parents = parents
        self.calls = []

    def GetParentElement(self, raw):
        self.calls.append(raw)
        return self.parents.get(raw)


class FakeRaw:
    """记录 provider 收到的 scope；FindAll 回构造时给定的命中项。"""

    def __init__(self, hits=()):
        self.hits = list(hits)
        self.scopes = []

    def FindAll(self, scope, cond):
        self.scopes.append(scope)
        return FakeArray(self.hits)

    def FindFirst(self, scope, cond):
        self.scopes.append(scope)
        return self.hits[0] if self.hits else None

    def FindAllBuildCache(self, scope, cond, cache):
        raise AssertionError('本文件不该走缓存路径')


class FakeRuntime:
    true_condition = 'TRUE'

    def __init__(self, parents):
        self.raw_walker = FakeWalker(parents)
        self.stale = False

    def property_condition(self, pid, value):
        return ('prop', pid, value)

    def and_condition(self, *conds):
        return ('and', conds)

    def compare_elements(self, a, b):
        if self.stale:
            raise UiaError('element not available', op='compare_elements')
        return a is b


def make(hits=(), chain=None):
    """``chain`` 形如 ``{'c1': SELF, 'deep': 'x', 'x': SELF}``：raw -> 父 raw。"""
    el = None

    class Runtime(FakeRuntime):
        def __init__(self):
            self.raw_walker = FakeWalker({})
            self.stale = False

    rt = Runtime()
    el = Element(rt, FakeRaw(list(hits)))
    table = {}
    for child, parent in (chain or {}).items():
        table[child] = el.raw if parent is SELF else parent
    rt.raw_walker.parents = table
    return el, rt, el.raw


def test_depth_one_uses_native_children_scope():
    el, rt, raw = make()
    raw.hits = ['a', 'b']
    got = el.find_all(cached=False, depth=1, name='x')
    assert raw.scopes == [SCOPE_CHILDREN]
    assert [e.raw for e in got] == ['a', 'b']


def test_depth_one_never_walks_parents():
    el, rt, raw = make(hits=['a', 'b'], chain={'a': SELF, 'b': SELF})
    assert len(el.find_all(cached=False, depth=1)) == 2
    assert rt.raw_walker.calls == []


def test_depth_two_drops_grandgrandchildren():
    # self > x(1) > deep(2) > d2(3)
    el, rt, raw = make(hits=['c1', 'deep', 'd2'],
                       chain={'c1': SELF, 'x': SELF, 'deep': 'x', 'd2': 'deep'})
    assert [e.raw for e in el.find_all(cached=False, depth=2)] == ['c1', 'deep']
    assert raw.scopes == [SCOPE_DESCENDANTS]


def test_depth_two_keeps_orphan_out():
    el, rt, raw = make(hits=['c1', 'lost'], chain={'c1': SELF})
    assert [e.raw for e in el.find_all(cached=False, depth=2)] == ['c1']


def test_depth_prune_treats_stale_as_out():
    el, rt, raw = make(hits=['c1'], chain={'c1': SELF})
    rt.stale = True                      # 中途元素失效：按「不在范围内」丢，不炸整个查找
    assert el.find_all(cached=False, depth=2) == []


@pytest.mark.parametrize('bad', [0, -1, 1.0, '2', True])
def test_bad_depth_rejected_before_touching_runtime(bad):
    el, rt, raw = make(hits=['a'])
    with pytest.raises(ValueError):
        el.find_all(cached=False, depth=bad)
    assert raw.scopes == []              # 一次查找都没发


def test_find_first_depth_one_uses_native_children_scope():
    el, rt, raw = make(hits=['a'])
    assert el.find_first(depth=1, name='x').raw == 'a'
    assert raw.scopes == [SCOPE_CHILDREN]


def test_find_first_depth_two_delegates_to_find_all():
    el, rt, raw = make(hits=['c1'], chain={'c1': SELF})
    assert el.find_first(depth=2, name='x').raw == 'c1'
    assert raw.scopes == [SCOPE_DESCENDANTS]


def test_find_first_depth_two_stops_after_first_hit():
    # 首个命中就在范围内：只走一次父链，不把后面的命中都裁一遍
    el, rt, raw = make(hits=['deep', 'c1'], chain={'x': SELF, 'deep': 'x', 'c1': SELF})
    assert el.find_first(depth=2, name='x').raw == 'deep'
    assert len(rt.raw_walker.calls) == 2        # deep → x → self，命中即停


def test_find_first_depth_two_skips_out_of_range_then_hits():
    # 首个命中超层（self > x > deep > d2：d2 是第 3 层）→ 继续看下一个
    el, rt, raw = make(hits=['d2', 'c1'],
                       chain={'x': SELF, 'deep': 'x', 'd2': 'deep', 'c1': SELF})
    assert el.find_first(depth=2, name='x').raw == 'c1'
    assert len(rt.raw_walker.calls) == 3        # d2 走 2 步 + c1 走 1 步


def test_find_first_depth_two_empty_returns_none():
    el, rt, raw = make(hits=[])
    assert el.find_first(depth=2, name='x') is None


def test_find_first_bad_depth_rejected():
    el, rt, raw = make(hits=['a'])
    with pytest.raises(ValueError):
        el.find_first(depth=0)
    assert raw.scopes == []


def test_default_path_unchanged():
    el, rt, raw = make(hits=['a'])
    el.find_all(cached=False, name='x')
    assert raw.scopes == [SCOPE_DESCENDANTS]
