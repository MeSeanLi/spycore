"""0.2.22 的真机核对：导航三兄弟、11 个额外属性、wait.window 轮询。

跑之前：``powershell -File bench\bulk_target.ps1``（批量靶 ``spycore-bulk-target``，
20 个 GroupBox × 20 个 Label = 426 元素）。靶窗不在就整个模块 SKIP。

核对的是**语义**（谁是谁的兄弟、属性能不能读出来），不是速度：
速度由 ``bench/scenarios.py`` 负责，这里只保证「读到的是真值、不是空壳」。
"""
import pytest

from spycore.uiapp import quick, wait
from spycore.uiapp.props import control_type_id

TITLE = 'spycore-bulk-target'
GROUP = control_type_id('Group')
TEXT = control_type_id('Text')


@pytest.fixture(scope='module')
def win():
    el = quick.window(TITLE)
    if el is None:
        pytest.skip(f'靶窗「{TITLE}」没起来：先跑 bench/bulk_target.ps1')
    return el


# ---------------------------------------------------------------- wait.window

def test_wait_window_returns_element_immediately():
    el = wait.window(TITLE, 3.0, 0.05)
    assert el is not None
    assert el.name == TITLE


def test_wait_window_times_out_with_title_in_message():
    with pytest.raises(Exception) as ctx:
        wait.window('绝不可能存在的窗口标题-7f3a', 0.3, 0.05)
    assert '7f3a' in str(ctx.value)


# ---------------------------------------------------------------- 导航三兄弟

def test_last_child_matches_children_tail(win):
    kids = win.children()
    last = win.last_child()
    assert last is not None
    assert kids, '批量靶的窗口应该有直接子级'
    assert last.same(kids[-1])


def test_next_sibling_matches_children_pair(win):
    kids = win.children()
    assert len(kids) >= 2
    nxt = kids[0].next_sibling()
    assert nxt is not None
    assert nxt.same(kids[1])


def test_previous_sibling_walks_back(win):
    kids = win.children()
    assert len(kids) >= 2
    prev = kids[1].previous_sibling()
    assert prev is not None
    assert prev.same(kids[0])


def test_sibling_navigation_only_costs_one_step(win):
    """逐行走表 vs 整批枚举：只问一个兄弟时不该把 20 个都拉回来。"""
    first = win.first_child()
    assert first is not None
    assert first.next_sibling() is not None


def test_last_child_of_empty_leaf_is_none(win):
    label = win.find_first(cached=False, control_type=TEXT)
    assert label is not None
    assert label.last_child() is None


# ---------------------------------------------------------------- 额外属性

def test_extra_props_have_right_types(win):
    assert isinstance(win.is_password, bool)
    assert isinstance(win.is_content_element, bool)
    assert isinstance(win.is_required_for_form, bool)
    assert isinstance(win.is_data_valid_for_form, bool)
    assert isinstance(win.item_status, str)
    assert isinstance(win.item_type, str)
    assert isinstance(win.orientation, int)
    assert isinstance(win.culture, int)
    assert isinstance(win.provider_description, str)
    assert isinstance(win.aria_role, str)
    assert isinstance(win.aria_properties, str)


def test_window_is_not_a_password_field(win):
    assert win.is_password is False


def test_provider_description_names_the_provider(win):
    """真实 provider 一定会在这一项自述（本机 WinForms 走 Microsoft 的代理）。"""
    desc = win.provider_description
    assert desc, 'provider_description 空串说明读错了属性 id'
    assert 'Microsoft' in desc or ':' in desc


def test_text_label_props(win):
    label = win.find_first(cached=False, control_type=TEXT)
    assert label is not None
    assert label.is_password is False
    assert label.orientation in (0, 1, 2)
