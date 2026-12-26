"""uiapp 层无 COM 依赖的单元测试。

覆盖：属性归一化、控件类型名、Node 遍历、build_tree 的深度/节点上限/取消、
异常分类、Metrics 计数。真正调 UIA 的部分在 ``_team/bench_uiapp.py``，
不放进 pytest——它依赖真实桌面，CI 上必然不稳定。
"""

from __future__ import annotations

import pytest

from spycore.uiapp.errors import UiaCancelled, UiaPatternUnsupported, UiaStale, UiaTargetGone, classify
from spycore.uiapp.metrics import Metrics
from spycore.uiapp.props import control_type_name, normalize, rect_size
from spycore.uiapp.screen import contains_point
from spycore.uiapi.walk import Node, PROGRESS_STRIDE, build_tree


class FakeEl:
    """最小的 Element 替身：只有 build_tree 会碰的属性与 children()。"""

    def __init__(self, name='', control_type=50000, children=(), *, class_name='', aid=''):
        self._children = list(children)
        self.name = name
        self.control_type = control_type
        self.control_type_name = control_type_name(control_type)
        self.class_name = class_name
        self.automation_id = aid
        self.rect = (0, 0, 10, 10)
        self.runtime_id = ()
        self.process_id = 1
        self.framework_id = 'Win32'
        self.is_enabled = True
        self.is_offscreen = False

    def children(self, *, cached=True):
        return list(self._children)

    def prime_subtree(self):
        """默认不支持子树缓存：返回 None 让 build_tree 走逐层枚举这条老路。

        真机上的 Element 会一次把整棵子树装进缓存（见 element.prime_subtree），
        这个替身刻意**不**模拟它 —— 老路必须一直有一条用例守着，否则哪天子树
        缓存在某个 provider 上失效，没人知道回退分支还在不在。
        """
        return None


# ---------------------------------------------------------------- 属性归一化


def test_normalize_rect_from_cached_double_array():
    """缓存路径的矩形是 double[4] = (left, top, 宽, 高)，必须换算成 right/bottom。"""
    assert normalize(30001, (1783.0, 0.0, 137.0, 36.0)) == (1783, 0, 1920, 36)


def test_normalize_rect_from_rect_struct():
    class Rect:
        left, top, right, bottom = 10, 20, 110, 220

    assert normalize(30001, Rect()) == (10, 20, 110, 220)


def test_normalize_runtime_id_rejects_garbage():
    assert normalize(30000, None) == ()
    assert normalize(30000, [1, 2, 3]) == (1, 2, 3)


def test_normalize_strings_and_bools():
    assert normalize(30005, None) == ''
    assert normalize(30005, '确定') == '确定'
    assert normalize(30010, 1) is True
    assert normalize(30010, 0) is False


def test_control_type_name_known_and_unknown():
    assert control_type_name(50000) == 'Button'
    assert control_type_name(50032) == 'Window'
    assert control_type_name(59999) == 'Custom'


def test_rect_size_clamps_negative():
    assert rect_size((10, 20, 130, 60)) == (120, 40)
    assert rect_size((10, 20, 5, 3)) == (0, 0)
    assert rect_size(None) == (0, 0)


# ---------------------------------------------------------------- 屏幕范围


def test_virtual_bounds_accepts_negative_origin():
    """副屏放到左侧时虚拟屏左边界为负，判定不能假设从 0 起算。"""
    bounds = (-1920, 0, 1920, 1080)
    assert contains_point(-1920, 0, bounds) is True
    assert contains_point(-1, 500, bounds) is True
    assert contains_point(-1921, 500, bounds) is False
    assert contains_point(1920, 500, bounds) is False      # 右开


def test_contains_point_rejects_points_without_monitor():
    """屏幕外的坐标：UIA 会回主屏桌面，必须在进 UIA 前挡掉。"""
    bounds = (0, 0, 3840, 1080)
    assert contains_point(2500, 500, bounds) is True       # 副屏
    assert contains_point(-500, 500, bounds) is False      # 左侧没有屏
    assert contains_point(500, 1200, bounds) is False      # 下边界外


def test_stale_node_keeps_placeholder_and_counts():
    """单个节点失效只留占位，不毁掉整棵树（资源监视器那种每秒重画的界面）。"""
    class StaleEl(FakeEl):
        @property
        def name(self):
            raise UiaStale('元素已失效', hresult=0x80040201, op='get_live')

        @name.setter
        def name(self, value):
            pass

    dead = StaleEl('x')
    root = FakeEl('root', children=[dead, FakeEl('alive')])
    metrics = Metrics()
    tree, _truncated = build_tree(root, cached=True, metrics=metrics)
    assert [c.stale for c in tree.children] == [True, False]
    assert metrics.count('stale') == 1
    assert tree.children[0].children == []


# ---------------------------------------------------------------- 树


def sample_tree():
    leaf_a = FakeEl('a', 50000)
    leaf_b = FakeEl('b', 50020)
    mid = FakeEl('mid', 50026, children=[leaf_a, leaf_b])
    tail = FakeEl('tail', 50000)
    return FakeEl('root', 50032, children=[mid, tail])


def test_build_tree_shapes_and_order():
    root, truncated = build_tree(sample_tree())
    assert not truncated
    assert [c.name for c in root.children] == ['mid', 'tail']
    assert [c.name for c in root.children[0].children] == ['a', 'b']
    assert root.children[0].children[0].depth == 2


def test_build_tree_depth_limit():
    root, _ = build_tree(sample_tree(), max_depth=1)
    assert [c.name for c in root.children] == ['mid', 'tail']
    assert root.children[0].children == []


def test_build_tree_node_budget():
    root, truncated = build_tree(sample_tree(), max_nodes=2)
    assert truncated
    assert len(root.children) == 1


def test_build_tree_should_descend_skips_branch():
    root, _ = build_tree(sample_tree(), should_descend=lambda node: node.name != 'mid')
    assert root.children[0].name == 'mid'
    assert root.children[0].children == []


def test_build_tree_cancel_raises():
    def cancel():
        return True

    with pytest.raises(UiaCancelled):
        build_tree(sample_tree(), should_cancel=cancel)


def test_build_tree_progress_called():
    seen = []
    build_tree(sample_tree(), on_progress=seen.append)
    assert all(isinstance(x, int) for x in seen)


def test_progress_stride_is_sane():
    assert 32 <= PROGRESS_STRIDE <= 1024


def test_node_iter_descendants_and_label():
    root, _ = build_tree(sample_tree())
    names = [n.label for n in root.iter_descendants()]
    assert names == ['mid', 'a', 'b', 'tail']
    assert Node(name='').label == ''
    assert Node(class_name='K').label == 'K'


def test_metrics_split_enumerate_and_read():
    metrics = Metrics()
    build_tree(sample_tree(), metrics=metrics)
    assert metrics.count('nodes') == 5
    assert metrics.ms('read') >= 0
    assert metrics.ms('enumerate') >= 0
    assert 'ms' in metrics.report()


# ---------------------------------------------------------------- 异常


def test_classify_maps_hresults():
    class COMError(Exception):
        def __init__(self, hresult):
            super().__init__('boom')
            self.hresult = hresult

    assert isinstance(classify(COMError(0x80040201)), UiaStale)
    assert isinstance(classify(COMError(0x80040204)), UiaPatternUnsupported)
    assert isinstance(classify(COMError(0x800706BA)), UiaTargetGone)
    # 有符号 hresult 也要能认
    signed = 0x80040201 - 0x100000000
    assert isinstance(classify(COMError(signed)), UiaStale)


def test_classify_passthrough_and_plain_error():
    already = UiaStale('早就是本层异常')
    assert classify(already) is already
    plain = classify(ValueError('没 hresult'))
    assert plain.hresult is None


def test_error_message_carries_op_and_hresult():
    class COMError(Exception):
        hresult = 0x80040201

    err = classify(COMError(), op='find_all', detail='目标窗口')
    assert 'find_all' in str(err)
    assert '0x80040201' in str(err)


# ---------------------------------------------------------------- NULL 指针语义


def test_is_null_pointer_recognises_comtypes_quirk():
    from spycore.uiapp.errors import is_null_pointer

    assert is_null_pointer(ValueError('NULL COM pointer access'))
    assert not is_null_pointer(ValueError('别的问题'))


class FakeRuntime:
    true_condition = object()
    cache_request = object()

    def property_condition(self, pid, value):
        return object()

    def and_condition(self, *conditions):
        return object()


class NullRaw:
    """模拟 WinForms：FindFirst 没命中就抛 NULL 指针，而不是返回 None。"""

    def FindFirst(self, scope, cond):
        raise ValueError('NULL COM pointer access')

    def FindFirstBuildCache(self, scope, cond, cache):
        raise ValueError('NULL COM pointer access')

    def FindAll(self, scope, cond):
        raise ValueError('NULL COM pointer access')

    def FindAllBuildCache(self, scope, cond, cache):
        raise ValueError('NULL COM pointer access')

    def GetCurrentPattern(self, pid):
        raise ValueError('NULL COM pointer access')


def test_find_first_null_becomes_none():
    from spycore.uiapp.element import Element

    element = Element(FakeRuntime(), NullRaw(), cached=False)
    assert element.find_first(name='不存在') is None
    assert element.find_first(name='不存在', cached=True) is None


def test_find_all_null_is_not_empty():
    """NULL 不等于「没命中」，不能再被静默当成 []。

    0.2.4~0.2.7 的 `NullRaw` 语义是「provider 回了 NULL 数组」，旧实现把它当空
    列表返回（假绿）；0.2.8 起带退避重试，几次都是 NULL 就抛 UiaError。「真的
    没命中」provider 回的是有效空数组（见 test_find_all_empty_array_is_not_retried）。
    """
    from spycore.uiapp.element import Element
    from spycore.uiapp.errors import UiaError

    element = Element(FakeRuntime(), NullRaw(), cached=False)
    for cached in (True, False):
        try:
            element.find_all(name='不存在', cached=cached)
        except UiaError as exc:
            assert 'NULL' in str(exc)
        else:
            raise AssertionError(f'cached={cached} 时 NULL 被当成了空结果')


def test_pattern_null_becomes_none():
    from spycore.uiapp.element import Element

    element = Element(FakeRuntime(), NullRaw(), cached=False)
    assert element.pattern(10000) is None


# ---------------------------------------------------------------- 崩溃哨兵


def _nodes():
    return [Node(name='a', depth=1), Node(name='b', depth=2),
            Node(name='c', depth=2), Node(name='d', depth=3)]


def test_process_guard_raises_with_last_stop():
    from spycore.uiapp.errors import UiaTargetGone
    from spycore.uiapi.guard import ProcessGuard

    alive = [True, False]
    guard = ProcessGuard(1234, every=2, is_alive=lambda pid: alive.pop(0) if alive else False)
    with pytest.raises(UiaTargetGone) as info:
        for node in _nodes():
            guard.check(node)
    message = str(info.value)
    assert '第 4 个节点' in message
    assert 'depth=3' in message


def test_process_guard_silent_while_alive():
    from spycore.uiapi.guard import ProcessGuard

    guard = ProcessGuard(1, every=2, is_alive=lambda pid: True)
    for node in _nodes():
        guard.check(node)
    assert guard.count == 4



# ---------------------------------------------------------------- E_ACCESSDENIED 语义（S-1）


def _dead_or_denied_element(*, alive):
    """构造一个只实现「读属性就抛 E_ACCESSDENIED」的 Element 替身。

    ``alive=True`` 时 ProcessId 探测能读通（真权限问题），
    ``alive=False`` 时探测也失败（元素已不可达 → 应判失效）。
    """
    import types

    from spycore.uiapp.element import Element
    from spycore.uiapp.props import PROPERTY_IDS

    class COMError(Exception):
        hresult = 0x80070005

    class Raw:
        @property
        def CurrentName(self):
            raise COMError('boom')

        def GetCurrentPropertyValue(self, pid):
            if pid == PROPERTY_IDS['process_id'] and alive:
                return 1234
            raise COMError('boom')

        def GetCachedPropertyValue(self, pid):
            raise COMError('boom')

        def GetFirstChildElement(self, *_args):
            raise COMError('boom')

    el = Element.__new__(Element)
    el._runtime = types.SimpleNamespace(
        module=None,
        walker=Raw(),
        true_condition=None,
        subtree_cache_request=None,
    )
    el._raw = Raw()
    el._cache = None
    el._subtree_cached = False
    el._tid = __import__('threading').get_ident()   # 造它的就是当前线程
    return el


def test_access_denied_on_dead_element_becomes_stale():
    from spycore.uiapp.errors import UiaAccessDenied, UiaStale

    el = _dead_or_denied_element(alive=False)
    with pytest.raises(UiaStale) as info:
        _ = el.name
    assert not isinstance(info.value, UiaAccessDenied)
    assert info.value.hresult == 0x80070005
    assert 'get_live' in str(info.value)


def test_access_denied_on_live_element_stays_access_denied():
    from spycore.uiapp.errors import UiaAccessDenied

    el = _dead_or_denied_element(alive=True)
    with pytest.raises(UiaAccessDenied):
        _ = el.name


def test_access_denied_on_dead_element_in_children_path_also_stale():
    from spycore.uiapp.errors import UiaStale

    el = _dead_or_denied_element(alive=False)
    with pytest.raises(UiaStale):
        el.children()

# ---------------------------------------------------------------- 跨线程护栏（S-3）


def _cross_thread_call(el, strict=None):
    """在另一个线程里读一次 el.name，返回 (异常, 警告文本列表)。"""
    import threading
    import warnings

    from spycore.uiapp import element as mod

    old = mod._STRICT_THREAD
    if strict is not None:
        mod._STRICT_THREAD = strict
    out = {'exc': None, 'warn': []}

    def run():
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            try:
                _ = el.name
            except Exception as exc:          # noqa: BLE001  假 raw 必抛
                out['exc'] = exc
        out['warn'] = [str(w.message) for w in caught]

    try:
        t = threading.Thread(target=run)
        t.start()
        t.join()
    finally:
        mod._STRICT_THREAD = old
    return out['exc'], out['warn']


def test_cross_thread_warns():
    el = _dead_or_denied_element(alive=True)
    _exc, warns = _cross_thread_call(el)
    assert [w for w in warns if '非创建线程' in w], warns


def test_cross_thread_warns_only_once_per_runtime():
    el = _dead_or_denied_element(alive=True)
    _cross_thread_call(el)                    # 第一次：runtime 打标
    _exc, warns = _cross_thread_call(el)
    assert not [w for w in warns if '非创建线程' in w], warns


def test_cross_thread_silent_in_own_thread():
    el = _dead_or_denied_element(alive=True)
    import warnings

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        try:
            _ = el.name
        except Exception:                     # noqa: BLE001
            pass
    assert not [w for w in caught if '非创建线程' in str(w.message)]


def test_cross_thread_strict_mode_raises():
    from spycore.uiapp.errors import UiaWrongThread

    el = _dead_or_denied_element(alive=True)
    exc, warns = _cross_thread_call(el, strict=True)
    assert isinstance(exc, UiaWrongThread), exc
    assert not [w for w in warns if '非创建线程' in w], warns

# ---------------------------------------------------------------- 缓存请求被拒绝时的降级


def test_find_all_falls_back_when_provider_rejects_cache():
    import types
    import warnings

    from spycore.uiapp.element import Element

    class COMError(Exception):
        hresult = -2147467259          # E_FAIL

    class Found:
        Length = 2

        @staticmethod
        def GetElement(i):
            return f'raw{i}'

    class Raw:
        def FindAllBuildCache(self, *_args):
            raise COMError('nope')

        def FindAll(self, *_args):
            return Found()

    el = Element.__new__(Element)
    el._runtime = types.SimpleNamespace(cache_request=None, true_condition=None,
                                        and_condition=lambda *a: None,
                                        property_condition=lambda pid, val: None)
    el._raw = Raw()
    el._cache = None
    el._subtree_cached = False
    el._tid = __import__('threading').get_ident()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        kids = el.find_all(name='x')
    assert [k.raw for k in kids] == ['raw0', 'raw1']
    assert all(not k.is_cached for k in kids), '降级后不应谎报带缓存'
    assert [w for w in caught if '拒绝' in str(w.message)], caught


def test_find_first_falls_back_when_provider_rejects_cache():
    import types
    import warnings

    from spycore.uiapp.element import Element

    class COMError(Exception):
        hresult = -2147467259

    class Raw:
        def FindFirstBuildCache(self, *_args):
            raise COMError('nope')

        def FindFirst(self, *_args):
            return 'raw-x'

    el = Element.__new__(Element)
    el._runtime = types.SimpleNamespace(cache_request=None, true_condition=None,
                                        and_condition=lambda *a: None,
                                        property_condition=lambda pid, val: None)
    el._raw = Raw()
    el._cache = None
    el._subtree_cached = False
    el._tid = __import__('threading').get_ident()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        hit = el.find_first(name='x', cached=True)
    assert hit is not None and hit.raw == 'raw-x' and not hit.is_cached
    assert [w for w in caught if '拒绝' in str(w.message)], caught


def test_pattern_null_pointer_counts_as_unsupported():
    """provider 交回值为 NULL 的指针对象时，pattern() 必须回 None 而不是漏出去。

    真机对应：记事本的 Edit 对 TextPattern(10014) 就回 NULL 指针，
    漏出去后在 text() 里变成 AttributeError: 'POINTER(IUnknown)' has no attribute 'DocumentRange'。
    """
    import types

    from spycore.uiapp.element import Element

    class NullPointer:
        """comtypes 的 NULL 指针：不是 None，但 bool() 为假。"""

        def __bool__(self):
            return False

    class Raw:
        def GetCurrentPattern(self, _pid):
            return NullPointer()

    el = Element.__new__(Element)
    el._runtime = types.SimpleNamespace(module=None)
    el._raw = Raw()
    el._cache = None
    el._subtree_cached = False
    el._tid = __import__('threading').get_ident()
    assert el.pattern(10014) is None


def test_actions_public_constants_are_usable_duck_types():
    """外部用户要能直接拿现成动作对象，不必自己造类。"""
    from spycore.uiapp import actions as A

    for mark in (A.INVOKE, A.CLICK, A.EXPAND, A.SET_VALUE):
        assert isinstance(mark.name, str) and mark.name
    assert A.action('X', pattern='Invoke', member='Invoke', args=[1]).args == (1,)
    # 元素级动作不需要 pattern，能在没有真控件时判 True
    assert A.can_apply(object(), A.CLICK) is True


def test_text_reads_value_pattern_via_current_value():
    """comtypes 的 ValuePattern getter 叫 CurrentValue，不叫 Value。

    真机对应：记事本 Edit 的 text() 在 0.2.4 会抛 UiaError [text] value，
    根因就是直接读 ``pattern.Value`` —— 该属性在 comtypes 里根本不存在。
    """
    import types

    from spycore.uiapp.element import Element

    class FakeValue:
        def CurrentValue(self):
            return 'hello'

    class Raw:
        def GetCurrentPattern(self, pid):
            return FakeValue() if pid == 10002 else None

    el = Element.__new__(Element)
    el._runtime = types.SimpleNamespace(module=None)
    el._raw = Raw()
    el._cache = None
    el._subtree_cached = False
    el._tid = __import__('threading').get_ident()
    assert el.text() == 'hello'

# ---------------------------------------------------------------- 0.2.7 缓存
def _fake_el_with_patterns(get_pattern):
    """造一个只带 pattern 相关槽的 Element 替身（不起 COM）。"""
    import threading
    import types

    from spycore.uiapp.element import Element

    class Raw:
        calls = 0

        def GetCurrentPattern(self, pid):
            Raw.calls += 1
            return get_pattern(pid)

    el = Element.__new__(Element)
    el._runtime = types.SimpleNamespace(module=None)
    el._raw = Raw()
    el._cache = None
    el._subtree_cached = False
    el._tid = threading.get_ident()
    return el, Raw


def test_pattern_repeat_hits_local_cache():
    """同一个控件反复要同一个 Pattern，只该往 provider 跑一次。

    真机依据：``GetCurrentPattern`` 一次约 0.13 ms（资源监视器），RPA 里
    「动作/状态读」几乎都在重复要同一个 Pattern，重复往返是纯浪费。
    """
    class Pat:
        CurrentValue = 'v'

    el, Raw = _fake_el_with_patterns(lambda pid: Pat())
    first = el.pattern(10002)
    second = el.pattern(10002)
    assert first is second
    assert Raw.calls == 1


def test_pattern_unsupported_is_cached_too():
    """「不支持」也要记下来：记事本 Edit 对 TextPattern 每次必败，不该每次去撞。"""
    el, Raw = _fake_el_with_patterns(lambda pid: None)
    assert el.pattern(10014) is None
    assert el.pattern(10014) is None
    assert Raw.calls == 1


def test_clear_patterns_forces_refetch():
    """控件换了能力时 clear_patterns() 能作废缓存。"""
    class Pat:
        pass

    el, Raw = _fake_el_with_patterns(lambda pid: Pat())
    el.pattern(10002)
    el.clear_patterns()
    el.pattern(10002)
    assert Raw.calls == 2


def test_pattern_cache_survives_handmade_element_without_slot():
    """手工 ``Element.__new__`` 的替身没设 ``_patterns``，pattern() 也不能炸。"""
    import threading
    import types

    from spycore.uiapp.element import Element

    class Raw:
        def GetCurrentPattern(self, pid):
            return None

    el = Element.__new__(Element)
    el._runtime = types.SimpleNamespace(module=None)
    el._raw = Raw()
    el._cache = None
    el._subtree_cached = False
    el._tid = threading.get_ident()
    assert el.pattern(10002) is None


def test_root_element_is_cached_per_runtime(monkeypatch):
    """桌面根按 runtime 缓存：GetRootElement 每次 ~0.06 ms，热路径里是白花的。"""
    import types

    from spycore.uiapp import quick

    calls = []

    class FakeRuntime:
        def __init__(self):
            self.module = None

        def root(self):
            calls.append(1)
            return object()

    rt = FakeRuntime()
    monkeypatch.setattr(quick, 'thread_runtime', lambda: rt)
    a = quick.root_element()
    b = quick.root_element()
    assert a is b
    assert len(calls) == 1


def test_find_all_bad_array_length_is_retried_and_wrapped():
    """数组「truthy 但坏掉」：读 Length 时才抛 NULL，也要算一次尝试并最终 UiaError。"""
    from spycore.uiapp.errors import UiaError

    class BadArr:
        @property
        def Length(self):
            raise ValueError('NULL COM pointer access')

        def __bool__(self):
            return True

    class Raw:
        calls = 0

        def FindAll(self, scope, cond):
            Raw.calls += 1
            return BadArr()

    el = _bare_el(Raw())
    try:
        el.find_all(scope=4, cached=False)
    except UiaError as exc:
        assert 'NULL' in str(exc)
        assert isinstance(exc.__cause__, ValueError)
    else:
        raise AssertionError('truthy 坏数组应抛 UiaError')
    assert Raw.calls == 3


def test_find_all_bad_get_element_is_wrapped():
    """Length 正常但 GetElement 抛 NULL：同样算一次尝试，不漏裸 ValueError。"""
    from spycore.uiapp.errors import UiaError

    class BadArr:
        Length = 2

        def GetElement(self, i):
            raise ValueError('NULL COM pointer access')

        def __bool__(self):
            return True

    class Raw:
        calls = 0

        def FindAll(self, scope, cond):
            Raw.calls += 1
            return BadArr()

    el = _bare_el(Raw())
    try:
        el.find_all(scope=4, cached=False)
    except UiaError as exc:
        assert isinstance(exc.__cause__, ValueError)
    else:
        raise AssertionError('GetElement 抛 NULL 应抛 UiaError')
    assert Raw.calls == 3


def test_find_all_three_null_value_error_keeps_cause():
    """三次都抛 NULL 时，最终 UiaError 要保留原始异常链。"""
    from spycore.uiapp.errors import UiaError

    class Raw:
        def FindAll(self, scope, cond):
            raise ValueError('NULL COM pointer access')

    el = _bare_el(Raw())
    try:
        el.find_all(scope=4, cached=False)
    except UiaError as exc:
        assert isinstance(exc.__cause__, ValueError)
        assert '抛' in str(exc)
    else:
        raise AssertionError('应抛 UiaError')


def test_null_pointer_match_is_not_substring():
    """只有 comtypes 那条固定消息才算 NULL；无关文案不该被白重试三趟。"""
    from spycore.uiapp.errors import is_null_pointer

    assert is_null_pointer(ValueError('NULL COM pointer access'))
    assert not is_null_pointer(ValueError('upstream said: NULL COM pointer is deprecated'))
    assert not is_null_pointer(ValueError('database connection lost'))


def test_find_all_foreign_value_error_is_translated_first_try():
    """非 NULL 的 ValueError：1 次就转 UiaError，保留 cause，不重试。"""
    from spycore.uiapp.errors import UiaError

    class Raw:
        calls = 0

        def FindAll(self, scope, cond):
            Raw.calls += 1
            raise ValueError('upstream said: NULL COM pointer is deprecated')

    el = _bare_el(Raw())
    try:
        el.find_all(scope=4, cached=False)
    except UiaError as exc:
        assert isinstance(exc.__cause__, ValueError)
    else:
        raise AssertionError('应抛 UiaError')
    assert Raw.calls == 1


def test_find_all_retries_when_null_arrives_as_value_error():
    """NULL 的第二种形态：comtypes 在访问时抛 ``ValueError: NULL COM pointer access``。

    这跟「回一个 NULL 数组指针」是同一件事，不能当空列表返回（第三方复核
    2026-12-26 建议-1）。
    """
    class Arr:
        Length = 1

        def GetElement(self, i):
            return object()

    class Raw:
        calls = 0

        def FindAll(self, scope, cond):
            Raw.calls += 1
            if Raw.calls < 3:
                raise ValueError('NULL COM pointer access')
            return Arr()

    el = _bare_el(Raw())
    assert len(el.find_all(scope=4, cached=False)) == 1
    assert Raw.calls == 3


def test_find_all_raises_when_null_keeps_coming_as_value_error():
    """三次都抛 NULL ValueError，也必须报 UiaError，而不是 []。"""
    from spycore.uiapp.errors import UiaError

    class Raw:
        calls = 0

        def FindAll(self, scope, cond):
            Raw.calls += 1
            raise ValueError('NULL COM pointer access')

    el = _bare_el(Raw())
    try:
        el.find_all(scope=4, cached=False)
    except UiaError as exc:
        assert 'NULL' in str(exc)
    else:
        raise AssertionError('应为 UiaError，实际返回了结果')
    assert Raw.calls == 3


def test_find_all_empty_array_is_not_retried():
    """真没命中：provider 回有效空数组，只问一次、返回 []。"""
    class Arr:
        Length = 0

    class Raw:
        calls = 0

        def FindAll(self, scope, cond):
            Raw.calls += 1
            return Arr()

    el = _bare_el(Raw())
    assert el.find_all(scope=4, cached=False) == []
    assert Raw.calls == 1


def _bare_el(raw):
    import threading
    import types

    from spycore.uiapp.element import Element

    el = Element.__new__(Element)
    el._runtime = types.SimpleNamespace(module=None, cache_request=None, _cache_warned=True,
                                    true_condition=None, property_condition=lambda *a: None,
                                    and_condition=lambda *a: None)
    el._raw = raw
    el._cache = None
    el._subtree_cached = False
    el._tid = threading.get_ident()
    return el


def test_find_all_retries_null_array_then_returns_hits():
    """provider 回 NULL 数组不等于「没命中」：真机 resmon 上第一次 NULL、第二次回 1 万多条。

    把 NULL 当空列表是假绿（明明命中却报 0 条）。这里要求重试一次并拿到结果。
    """
    class Arr:
        Length = 2

        def GetElement(self, i):
            return object()

    class Raw:
        calls = 0

        def FindAll(self, scope, cond):
            Raw.calls += 1
            return None if Raw.calls == 1 else Arr()

    el = _bare_el(Raw())
    got = el.find_all(scope=4, cached=False)
    assert len(got) == 2
    assert Raw.calls == 2


def test_find_all_survives_two_null_arrays():
    """连两次 NULL、第三次给结果也要拿到（资源监视器实测会连 NULL 两次）。"""
    class Arr:
        Length = 1

        def GetElement(self, i):
            return object()

    class Raw:
        calls = 0

        def FindAll(self, scope, cond):
            Raw.calls += 1
            return Arr() if Raw.calls >= 3 else None

    el = _bare_el(Raw())
    assert len(el.find_all(scope=4, cached=False)) == 1
    assert Raw.calls == 3


def test_find_all_raises_when_null_array_persists():
    """两次都是 NULL 就必须报错，不能悄悄返回 []。"""
    from spycore.uiapp.errors import UiaError

    class Raw:
        def FindAll(self, scope, cond):
            return None

    el = _bare_el(Raw())
    try:
        el.find_all(scope=4, cached=False)
    except UiaError as exc:
        assert 'NULL' in str(exc)
    else:
        raise AssertionError('应为 UiaError，实际返回了结果')


def test_com_apartment_nested_drops_runtime_only_at_outermost(monkeypatch):
    """嵌套套间不能在内层退出时丢掉本线程 Runtime。

    `find_top_window()` / `root_children()` / `top_level()` 内部各自再套一层
    `com_apartment()`；内层退出就 drop 的话，`with com_apartment(): root_element();
    find_top_window(...); root_element()` 里两次根不是同一个对象（第三方复核
    2026-12-26 的建议-1）。
    """
    from spycore.uiapp import quick

    drops, inits = [], []
    monkeypatch.setattr(quick.comtypes, 'CoInitialize', lambda: inits.append(1))
    monkeypatch.setattr(quick.comtypes, 'CoUninitialize', lambda: None)
    monkeypatch.setattr(quick, 'drop_thread_runtime', lambda: drops.append(1))

    with quick.com_apartment():
        with quick.com_apartment():
            pass
        assert drops == [], '内层退出不该 drop_thread_runtime'
    assert drops == [1], '最外层退出必须 drop_thread_runtime'
    assert len(inits) == 2
