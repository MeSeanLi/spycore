"""1.1.0 真机用例：三档校验与 Win32 捷径对账（需要 bench 靶窗）。

依赖 ``bench/action_target.ps1``（窗口名 ``spycore-action-target``，按钮 ``BTN``）。
靶窗不在就整类跳过 —— 它是环境前提，不是缺陷。
"""

from __future__ import annotations

import pytest

from spycore.uiapp import actions, diag, quick

TARGET = 'spycore-action-target'


@pytest.fixture(scope='module')
def window():
    win = quick.window(TARGET)
    if win is None:
        pytest.skip(f'靶窗 {TARGET} 不在（bench/action_target.ps1）')
    return win


def test_verify_tiers_all_click_the_real_button(window):
    btn = window.find_first(automation_id='BTN')
    assert btn is not None, '靶窗里应当有 BTN'
    for mode in ('none', 'alive', 'identity'):
        assert actions.click(btn, verify=mode) in ('Invoke', 'LegacyIAccessible', 'point')


def test_identity_tier_costs_one_extra_property_read(window):
    """identity 档只比 alive 多两次 RuntimeId 现读，不该出现别的往返。"""
    btn = window.find_first(automation_id='BTN')
    before = diag.counters().get('action.verify_no_id', 0)
    actions.click(btn, verify='identity')
    assert diag.counters().get('action.verify_no_id', 0) == before, \
        '真机 provider 应当能给出 RuntimeId，不该降到存活校验'


def test_win32_shortcuts_match_uia_on_real_window(window):
    """Win32 捷径与 UIA 同口径：矩形、类名、进程三者都要对得上。"""
    hwnd = int(window.native_window_handle)
    assert hwnd > 0
    assert quick.win32_rect(hwnd) == tuple(window.rect)
    assert quick.win32_class_name(hwnd) == window.class_name
    assert quick.win32_process_id(hwnd) == window.process_id


def test_rect_cross_check_records_nothing_when_they_agree(window):
    before = diag.counters().get('win32.rect_mismatch', 0)
    assert quick.rect_cross_check(window) == tuple(window.rect)
    assert diag.counters().get('win32.rect_mismatch', 0) == before


def test_rect_cross_check_flags_mismatch(window, monkeypatch):
    """对账不一致必须留下痕迹（不是静默采信）——把 Win32 那份改坏来模拟。"""
    diag.reset()
    monkeypatch.setattr(quick, 'win32_rect', lambda hwnd: (-1, -1, -1, -1))
    assert quick.rect_cross_check(window) == tuple(window.rect)   # UIA 仍是权威
    assert diag.counters().get('win32.rect_mismatch') == 1
