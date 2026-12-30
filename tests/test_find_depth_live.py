"""depth 的真机核对：批量靶 ``spycore-bulk-target``（20 GroupBox x 20 Label）。

跑之前：``powershell -File bench\bulk_target.ps1``。靶窗不在就整个模块 SKIP。

核对的是**范围语义**，不是速度：Label 挂在 GroupBox 下，所以
``depth=1`` 找 Text 必须是 0 个、``depth=2`` 才是 400 个。
本机实测（0.2.20，WinForms 批量靶）：`Group depth=1` 87.8 ms vs Descendants
1698 ms（同 20 个结果）；`Text depth=2` 2521 ms vs 1698 ms —— 裁剪不是加速器，
命中面大时反而更贵（每命中一项一次父链往返），这条也写在 README 里。
"""
import pytest

from spycore.uiapp import quick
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


def test_live_group_depth1_same_as_descendants(win):
    kids = win.find_all(cached=False, control_type=GROUP, depth=1)
    assert len(kids) == 20
    deep = win.find_all(cached=False, control_type=GROUP)
    assert len(deep) == 20                    # 这一层没有更深的 Group，两者应一致


def test_live_text_depth1_is_empty_depth2_is_400(win):
    assert win.find_all(cached=False, control_type=TEXT, depth=1) == []
    assert len(win.find_all(cached=False, control_type=TEXT, depth=2)) == 400
    assert len(win.find_all(cached=False, control_type=TEXT)) == 400


def test_live_find_first_respects_depth(win):
    assert win.find_first(depth=1, control_type=TEXT) is None
    assert win.find_first(depth=2, control_type=TEXT) is not None
    assert win.find_first(depth=1, control_type=GROUP) is not None


def test_live_bad_depth_raises_no_search(win):
    for bad in (0, -1, 1.5, '2', True):
        with pytest.raises(ValueError):
            win.find_all(cached=False, depth=bad)
