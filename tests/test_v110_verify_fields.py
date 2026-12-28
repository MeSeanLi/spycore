"""1.1.0：click 三档校验 + 建树字段集。

锁住三件事：

1. 默认档（``verify='none'``）与 1.0.0 一模一样：动作前不探活、不读 RuntimeId；
2. ``'alive'`` 只判句柄，``'identity'`` 必须比 RuntimeId —— 「窗口还在但控件被
   provider 重建」这种情形下 alive 放行、identity 抛 ``UiaStale``，这正是第三档
   存在的唯一理由（邻线 GCS 2026-12-28 回执里点明的那条）；
3. 建树字段集只请求给定属性；名字不认识当场报错，不静默少取。
"""

from __future__ import annotations

import pytest

from spycore.uiapp import actions, diag
from spycore.uiapp import props
from spycore.uiapp.element import Element
from spycore.uiapp.errors import UiaStale
from spycore.uiapp.patterns import PATTERN_IDS


# ------------------------------------------------------------ 建树字段集（纯数据）

class FakeRequest:
    def __init__(self):
        self.pids: list[int] = []
        self.TreeScope = None
        self.TreeFilter = None
        self.AutomationElementMode = None

    def AddProperty(self, pid):
        self.pids.append(int(pid))


class FakeUia:
    RawViewCondition = 'RAW-VIEW'

    def __init__(self):
        self.requests: list[FakeRequest] = []

    def CreateCacheRequest(self):
        req = FakeRequest()
        self.requests.append(req)
        return req

    def CreateTrueCondition(self):
        return 'TRUE-COND'


def build(**kwargs) -> FakeRequest:
    uia = FakeUia()
    props.build_tree_cache_request(uia, **kwargs)
    return uia.requests[-1]


def test_default_fields_keep_the_frozen_tree_scope():
    req = build()
    assert req.pids == [props.PROPERTY_IDS[k] for k in props.TREE_PROPERTY_KEYS]
    assert req.TreeScope == props.SCOPE_SUBTREE
    assert req.TreeFilter == 'TRUE-COND'
    assert req.AutomationElementMode == props.MODE_FULL


def test_identity_fields_request_only_those_five():
    req = build(fields=props.IDENTITY_FIELD_KEYS)
    assert req.pids == [props.PROPERTY_IDS[k] for k in props.IDENTITY_FIELD_KEYS]
    # 16 项 → 5 项，换的就是「provider 每节点每项往返」的钱
    assert len(req.pids) == 5
    assert props.PROPERTY_IDS['localized_control_type'] not in req.pids


def test_fields_unknown_name_is_reported_not_dropped():
    with pytest.raises(ValueError) as info:
        build(fields=('name', 'not_a_property'))
    assert 'not_a_property' in str(info.value)


def test_fields_reject_empty_and_bare_string():
    with pytest.raises(ValueError):
        build(fields=())
    with pytest.raises(TypeError):
        build(fields='name')


def test_fields_and_scope_are_independent():
    req = build(fields=('name',), scope=1, raw_view=True)
    assert req.pids == [props.PROPERTY_IDS['name']]
    assert req.TreeScope == 1
    assert req.TreeFilter == 'RAW-VIEW'


# ------------------------------------------------------------ 建树字段集（走 Element）

class EmptyArray:
    Length = 0

    def GetElement(self, index):
        raise IndexError(index)


class RouteRaw:
    """只关心「provider 收到哪份缓存请求」。"""

    def __init__(self):
        self.request = None

    def FindAllBuildCache(self, scope, condition, request):
        self.request = request
        return EmptyArray()


class RouteRuntime:
    true_condition = object()
    cache_request = object()
    subtree_cache_request = object()

    def __init__(self):
        self.calls: list[tuple] = []

    def cache_request_for(self, fields):
        self.calls.append(('find_all', tuple(fields)))
        return 'REQUEST-BY-FIELDS'

    def subtree_cache_request_for(self, fields):
        self.calls.append(('prime_subtree', tuple(fields)))
        return 'SUBTREE-BY-FIELDS'


def test_find_all_routes_through_fields_request():
    rt, raw = RouteRuntime(), RouteRaw()
    el = Element(rt, raw)
    el.find_all(fields=('name', 'rect'))
    assert raw.request == 'REQUEST-BY-FIELDS'
    assert rt.calls == [('find_all', ('name', 'rect'))]


def test_prime_subtree_routes_through_fields_request():
    rt, raw = RouteRuntime(), RouteRaw()
    el = Element(rt, raw)
    assert el.prime_subtree(fields=props.IDENTITY_FIELD_KEYS) == []
    assert raw.request == 'SUBTREE-BY-FIELDS'
    assert rt.calls == [('prime_subtree', tuple(props.IDENTITY_FIELD_KEYS))]


def test_fields_none_keeps_the_old_request_objects():
    """不传字段时必须是原来那两份请求对象本身，不是等价物。"""
    rt, raw = RouteRuntime(), RouteRaw()
    el = Element(rt, raw)
    el.find_all()
    assert raw.request is rt.cache_request
    el.prime_subtree()
    assert raw.request is rt.subtree_cache_request
    assert rt.calls == []


# ------------------------------------------------------------ 三档校验

class FakePattern:
    def __init__(self, owner):
        self._owner = owner

    def Invoke(self):
        self._owner.invoked += 1
        self._owner.on_invoke()


class RefusingPattern:
    """模式拿得到、执行时报错（真实 provider 的常见表现，不是 pattern() 就抛）。"""

    def __init__(self, owner):
        self._owner = owner

    def Invoke(self):
        self._owner.on_invoke()
        raise RuntimeError('pattern refused')


class FakeDelegate:
    def __init__(self, owner):
        self._owner = owner

    def DoDefaultAction(self):
        self._owner.on_invoke()


class FakeRaw:
    def __init__(self, owner):
        self._owner = owner

    def GetRuntimeId(self):
        self._owner.rid_reads += 1
        return list(self._owner.rid)


class FakeElement:
    """最小元素替身：只有句柄探针、rect、RuntimeId 与模式四件事。"""

    def __init__(self, rid=(7, 1), hwnd=None, on_invoke=None, refuse=False):
        self._hwnd_cache = hwnd
        self._raw = FakeRaw(self)
        self.rid = list(rid)
        self.rid_reads = 0
        self.invoked = 0
        self.on_invoke = on_invoke or (lambda: None)
        self.refuse = refuse
        self.rect = (10, 10, 60, 40)

    @property
    def raw(self):
        return self._raw

    def pattern(self, pid):
        if pid not in (PATTERN_IDS['Invoke'], PATTERN_IDS['LegacyIAccessible']):
            return None
        refuse_both = self.refuse == 'both'
        if (self.refuse and pid == PATTERN_IDS['Invoke']) or (
                refuse_both and pid == PATTERN_IDS['LegacyIAccessible']):
            return RefusingPattern(self)                # 模式存在但执行时拒绝
        return FakePattern(self) if pid == PATTERN_IDS['Invoke'] else FakeDelegate(self)


@pytest.fixture()
def no_mouse(monkeypatch):
    hits = []
    monkeypatch.setattr(actions._input, 'click_center',
                        lambda rect, **kw: hits.append(rect))
    return hits


def test_default_tier_never_probes(no_mouse):
    el = FakeElement()
    assert actions.click(el) == 'Invoke'
    assert el.rid_reads == 0                # 默认档不读 RuntimeId
    assert no_mouse == []


def test_default_tier_still_clicks_when_hwnd_dead(no_mouse):
    """默认档的语义就是「零校验」——句柄死了也照原样发出去，行为不变。"""
    el = FakeElement(hwnd=1)                # IsWindow(1) 恒为假
    assert actions.click(el) == 'Invoke'
    assert el.invoked == 1


def test_alive_tier_refuses_dead_hwnd_before_acting(no_mouse):
    el = FakeElement(hwnd=1)
    with pytest.raises(UiaStale):
        actions.click(el, verify='alive')
    assert el.invoked == 0
    assert no_mouse == []


def test_alive_tier_lets_rebuild_through(no_mouse):
    """窗口还在、控件被重建：alive 档看不出来（这正是它便宜的原因）。"""
    el = FakeElement(on_invoke=lambda: el.rid.__setitem__(1, 99))
    assert actions.click(el, verify='alive') == 'Invoke'
    assert el.rid == [7, 99]


def test_identity_tier_catches_rebuild(no_mouse):
    el = FakeElement(on_invoke=lambda: el.rid.__setitem__(1, 99))
    with pytest.raises(UiaStale) as info:
        actions.click(el, verify='identity')
    assert '重建' in str(info.value)
    assert el.rid_reads == 2                # 动作前一份指纹 + 动作后现读一次


def test_identity_tier_passes_when_nothing_changed(no_mouse):
    el = FakeElement()
    assert actions.click(el, verify='identity') == 'Invoke'
    assert el.rid_reads == 2


def test_identity_tier_degrades_loudly_without_runtime_id(no_mouse):
    """provider 给空 RuntimeId：没有判据就降级为存活校验，并在 diag 留痕。"""
    el = FakeElement(rid=())
    diag.reset()
    assert actions.click(el, verify='identity') == 'Invoke'
    assert diag.counters().get('action.verify_no_id') == 1


def test_pattern_refused_on_stale_does_not_fall_back_to_point(no_mouse):
    """模式报错 + 控件被重建：买了校验就不许退到坐标点击（会点到别处）。"""
    el = FakeElement(refuse=True, on_invoke=lambda: el.rid.__setitem__(1, 99))
    with pytest.raises(UiaStale):
        actions.click(el, verify='identity')
    assert no_mouse == []


def test_pattern_refused_without_verify_still_falls_back(no_mouse):
    el = FakeElement(refuse='both')
    assert actions.click(el) == 'point'
    assert len(no_mouse) == 1


def test_unknown_verify_mode_rejected():
    el = FakeElement()
    for bad in ('strict', 'yes', 1):
        with pytest.raises(actions.ActionUnsupported):
            actions.click(el, verify=bad)


def test_apply_click_honours_verify_and_can_apply(no_mouse):
    assert actions.can_apply(FakeElement(), actions.CLICK) is True
    el = FakeElement(on_invoke=lambda: el.rid.__setitem__(1, 99))
    with pytest.raises(UiaStale):
        actions.apply(el, actions.CLICK, verify='identity')
    assert actions.apply(FakeElement(), actions.CLICK) == 'Invoke'


def test_double_click_and_right_click_share_the_same_switch(monkeypatch):
    """多击/右键走的是坐标路，校验买在同一个开关上：坐标点击时控件被重建也要报。"""
    box = {}

    def rebuild(rect, **kw):
        box['el'].rid[1] = 99

    for act in (actions.DOUBLE_CLICK, actions.RIGHT_CLICK):
        box['el'] = FakeElement()
        monkeypatch.setattr(actions._input, 'click_center', rebuild)
        with pytest.raises(UiaStale):
            actions.apply(box['el'], act, verify='identity')
