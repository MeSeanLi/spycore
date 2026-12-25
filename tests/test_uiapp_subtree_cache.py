"""子树缓存：建树性能主路径的契约测试。

背景：逐层 ``FindAllBuildCache(Children)`` 是一层一次跨进程往返，几千个节点
就是几千次，任务管理器因此要十几秒。带上 ``TreeScope_Subtree`` 的缓存请求让
一次调用回来的每个子元素自带整棵子树，之后 ``GetCachedChildren`` 全是本地
结构展开（实测 4828 节点 13 ms）。

这里锁住四件事，任何一件失守性能都会静默退回慢路，而慢路是「能跑但十几秒」
—— 最难被发现的那类回归：

1. 刷过子树缓存时 ``children()`` 绝不问 provider（走 GetCachedChildren）；
2. 没刷过时按代价选路：默认走控件视图 walker（与老包同策略），
   显式 ``cached=True`` 才走 FindAllBuildCache；两条路都不许凭空返回空表；
3. ``prime_subtree`` 失败返回 None（provider 不吃子树缓存），不是抛异常；
4. 缓存里没有的属性（精简清单之外的）必须能读，且只现问一次。
"""

from __future__ import annotations

import pytest
from unittest import mock

from spycore.uiapp.element import Element, _not_cached
from spycore.uiapp.runtime import SCOPE_CHILDREN, SCOPE_SUBTREE
from spycore.uiapi.walk import build_tree


# ----------------------------------------------------------------- 替身

class FakeArray:
    def __init__(self, items=()):
        self._items = list(items)
        self.Length = len(self._items)

    def GetElement(self, index):
        return self._items[index]


class FakeError(Exception):
    """带 hresult 的失败，模拟 comtypes 的 COMError。"""

    def __init__(self, hresult):
        super().__init__(hresult)
        self.hresult = hresult


class FakeRaw:
    """最小 IUIAutomationElement 替身，只实现本节用到的几个入口。"""

    def __init__(self, kids=(), *, kids_on_cached=None, name='el'):
        self._kids = list(kids)
        self._kids_on_cached = (None if kids_on_cached is None
                                else list(kids_on_cached))
        self.name = name
        self.calls: list[str] = []

    # -- 结构 ----------------------------------------------------------
    def GetCachedChildren(self):
        self.calls.append('GetCachedChildren')
        if self._kids_on_cached is None:
            raise ValueError('NULL COM pointer access')   # 叶子节点的真实表现
        if not self._kids_on_cached:
            raise ValueError('NULL COM pointer access')
        return FakeArray(self._kids_on_cached)

    def FindAllBuildCache(self, scope, condition, request):
        self.calls.append(f'FindAllBuildCache:{scope}')
        if isinstance(self, BrokenRaw):
            raise FakeError(-2147467259)               # E_FAIL，资源监视器那类
        return FakeArray(self._kids)

    def GetCachedPropertyValue(self, pid):
        self.calls.append(f'GetCachedPropertyValue:{pid}')
        raise FakeError(-2147024809)                   # E_INVALIDARG：这项没缓存


class BrokenRaw(FakeRaw):
    pass


class FakeWalker:
    """遍历器替身：只回答「父」和「首个子级」，并记下被谁调用。"""

    def __init__(self, name):
        self.name = name
        self.calls = []

    def GetParentElement(self, raw):
        self.calls.append('GetParentElement')
        return None                                  # 桌面根：没有父

    def GetFirstChildElement(self, raw):
        self.calls.append('GetFirstChildElement')
        return None                                  # 叶子：一次往返收工


class ChainWalker:
    """会真的走一串兄弟的遍历器替身：首个子级 + 逐个下一个兄弟。"""

    def __init__(self, items=()):
        self._items = list(items)
        self.calls: list[str] = []

    def GetFirstChildElement(self, raw):
        self.calls.append('GetFirstChildElement')
        return self._items[0] if self._items else None

    def GetNextSiblingElement(self, raw):
        self.calls.append('GetNextSiblingElement')
        for i, item in enumerate(self._items):
            if item is raw:
                return self._items[i + 1] if i + 1 < len(self._items) else None
        return None


class FakeRuntime:
    """Element 用到的几个入口。"""

    def __init__(self):
        self.true_condition = object()
        self.subtree_cache_request = object()
        self.cache_request = object()
        # 两个遍历器都放上：视图口径错了会静默退化成「十秒建树」，
        # 所以谁被调用必须能在用例里看见（见 ViewConsistency）。
        self.walker = FakeWalker('control')
        self.raw_walker = FakeWalker('raw')


def make(raw, *, cached=False):
    return Element(FakeRuntime(), raw, cached=cached)


# ----------------------------------------------------------------- 1/2

def test_children_uses_cached_children_when_subtree_cached():
    """刷过子树缓存 → 一律本地展开，绝不问 provider。"""
    grandchild = FakeRaw(name='grandchild')
    child = FakeRaw([grandchild], kids_on_cached=[grandchild])
    root = FakeRaw([child], kids_on_cached=[child])
    element = make(root, cached=True)
    element._subtree_cached = True

    kids = element.children()

    assert [k.raw for k in kids] == [child]
    assert root.calls == ['GetCachedChildren'], root.calls
    # 子元素继承「子树已缓存」的标记，否则下一层又会退回慢路
    assert kids[0]._subtree_cached is True
    assert kids[0].is_cached is True


def test_children_uses_walker_without_subtree_cache():
    """没刷过子树缓存 → 默认走控件视图 walker（与老包 GetChildren 同策略）。

    实测：3 个子级，walker 兄弟走 3.2 ms，``FindAll(Children)`` + 缓存请求
    4.5 ms。这里锁住「默认不问 provider 全枚举」，否则会静默退回慢 1.3 ms 的路。
    """
    child = FakeRaw(name='child')
    root = FakeRaw([child])
    element = make(root, cached=True)
    element._runtime.walker = ChainWalker([child])

    kids = element.children()

    assert [k.raw for k in kids] == [child]
    assert root.calls == [], root.calls          # 没有 FindAllBuildCache
    assert element._runtime.walker.calls == ['GetFirstChildElement',
                                             'GetNextSiblingElement']


def test_children_cached_true_still_uses_find_all():
    """显式 ``cached=True``：仍走 FindAllBuildCache，属性随子元素一起带回。

    这是「子级成百上千、随后逐个读属性」时唯一划算的路，不能被上面的默认
    策略顺手删掉。
    """
    child = FakeRaw(name='child')
    root = FakeRaw([child])
    element = make(root, cached=True)

    kids = element.children(cached=True)

    assert [k.raw for k in kids] == [child]
    assert root.calls == [f'FindAllBuildCache:{SCOPE_CHILDREN}'], root.calls
    assert kids[0].is_cached is True


def test_leaf_under_subtree_cache_is_empty_not_slow_path():
    """叶子节点上 GetCachedChildren 抛 NULL，是「没有子级」而不是失败。"""
    leaf = FakeRaw(kids_on_cached=[])
    element = make(leaf, cached=True)
    element._subtree_cached = True

    assert element.children() == []
    assert leaf.calls == ['GetCachedChildren'], leaf.calls


# ----------------------------------------------------------------- 3

def test_prime_subtree_marks_children_and_uses_children_scope():
    child = FakeRaw(name='child')
    root = FakeRaw([child])

    got = make(root).prime_subtree()

    assert [c.raw for c in got] == [child]
    assert root.calls == [f'FindAllBuildCache:{SCOPE_CHILDREN}'], root.calls
    assert got[0]._subtree_cached is True


def test_prime_subtree_returns_none_when_provider_refuses():
    """provider 不支持子树缓存 → 返回 None 交给逐层枚举，不许抛。"""
    broken = BrokenRaw(kids_on_cached=[])

    assert make(broken).prime_subtree() is None


# ----------------------------------------------------------------- 4

def test_not_cached_only_accepts_cache_miss_codes():
    assert _not_cached(FakeError(-2147024809)) is True    # E_INVALIDARG
    assert _not_cached(FakeError(-2147467259)) is True    # E_FAIL
    assert _not_cached(FakeError(-2147220991)) is False   # 元素失效等真故障
    assert _not_cached(ValueError('NULL COM pointer access')) is False


def test_get_reads_live_once_for_property_outside_cache():
    """精简缓存清单之外的属性（help_text 等）要能读，且只现问一次。"""
    raw = FakeRaw()
    element = make(raw, cached=True)
    asked = []

    # Element 有 __slots__，实例上贴不了方法，只能打在类上
    with mock.patch.object(Element, '_read_live',
                           lambda self, pid: asked.append(pid) or 'help'):
        assert element._get(30013) == 'help'              # help_text
        assert element._get(30013) == 'help'
    assert asked == [30013], asked                         # 第二次不再往返
    assert raw.calls == ['GetCachedPropertyValue:30013'], raw.calls


# ----------------------------------------------------------------- 建树

class FakeNodeEl(FakeRaw):
    """给 build_tree 用的节点：既当 raw 也直接当 Element 替身太绕，这里只做
    数据容器，由 :class:`FakeElement` 包一层属性。"""


class FakeElement:
    """build_tree 需要的最小 Element：属性 + children() + prime_subtree()。"""

    def __init__(self, name='', kids=(), *, prime=None, kids_cached=()):
        self.name = name
        self.control_type = 50000
        self.control_type_name = 'Button'
        self.class_name = 'Fake'
        self.automation_id = ''
        self.rect = (0, 0, 10, 10)
        self.runtime_id = ()
        self.process_id = 1
        self.framework_id = 'Win32'
        self.is_enabled = True
        self.is_offscreen = False
        self._kids = list(kids)
        self._prime = prime
        self._kids_cached = list(kids_cached)
        self.children_calls = 0
        self.prime_calls = 0

    def children(self, *, cached=True):
        self.children_calls += 1
        return list(self._kids_cached if (cached and self._kids_cached) else self._kids)

    def prime_subtree(self):
        self.prime_calls += 1
        return None if self._prime is None else list(self._prime)


def test_build_tree_seeds_from_prime_subtree():
    """prime 成功时根节点不再 children()，深一层仍靠 children()（那时是本地展开）。"""
    leaf = FakeElement(name='leaf')
    mid = FakeElement(name='mid', kids=[leaf])
    root = FakeElement(name='root', kids=[mid], prime=[mid])

    tree, truncated = build_tree(root, cached=True)

    assert truncated is False
    assert root.prime_calls == 1
    assert root.children_calls == 0, '根节点不该再问一次 provider'
    assert mid.children_calls == 1, '下一层照旧走 children()'
    assert [c.name for c in tree.children] == ['mid']
    assert [g.name for g in tree.children[0].children] == ['leaf']


def test_build_tree_falls_back_when_prime_refuses():
    mid = FakeElement(name='mid')
    root = FakeElement(name='root', kids=[mid], prime=None)

    tree, _ = build_tree(root, cached=True)

    assert root.prime_calls == 1
    assert root.children_calls == 1, 'prime 拿不到就必须逐层枚举'
    assert [c.name for c in tree.children] == ['mid']


# ----------------------------------------------------------------- 5

class TestViewConsistency:
    """父链与子级必须是**同一个视图**（原始视图）。

    历史故障：``raw_children`` 挂的是 ``ControlViewWalker``，``parent`` 也是。
    控件视图会吞掉中间壳层（实测任务管理器
    ``NativeHWNDHost → TmWindow → Page(apptab_tables)`` 被压成
    ``NativeHWNDHost → WdcTab/TmScrollViewer``），于是「按 raw 建的树」与
    「祖先链」层级对不上：捕获时链认不到目标就退回逐节点 live 重扫
    （实测 2.5s → 6.6s），复核时按树生成的 Depth 必然报「层级没对上」。
    """

    def test_parent_walks_raw_view(self):
        runtime = FakeRuntime()
        element = Element(runtime, FakeRaw())
        assert element.parent() is None
        assert runtime.raw_walker.calls == ['GetParentElement']
        assert runtime.walker.calls == []

    def test_raw_children_walks_raw_view(self):
        runtime = FakeRuntime()
        element = Element(runtime, FakeRaw())
        assert element.raw_children() == []
        assert runtime.raw_walker.calls == ['GetFirstChildElement']
        assert runtime.walker.calls == []
