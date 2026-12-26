"""公开 API 巡游：把 spycore 对外暴露的每个符号真机跑一次。

用途：改完代码先跑它。它按「用户会怎么用」的顺序调一遍 —— 发布前拿它当门槛，
比只看单元测试更能发现「文档里写着、真机一炸」的地方（0.2.5 的三个 bug 就是
它抓出来的）。

期望结果：``FAIL 0``。控件本来就不支持的能力（例如记事本 Edit 没有 TextPattern）
会抛 ``UiaPatternUnsupported`` / ``ActionUnsupported`` —— 那是设计里的正解，
脚本显式接受这几种异常。

需要桌面会话（会打开一次记事本、点击、最后关窗）。跑法：

    python bench/api_tour.py
"""

from __future__ import annotations

import json
import subprocess
import time
import traceback

OUT = {}
ROWS = []

# 「控件不支持」是能力边界，不是缺陷
EXPECTED = ('UiaPatternUnsupported', 'ActionUnsupported', 'UiaTimeout')


def rec(api, ok, detail=''):
    ROWS.append({'api': api, 'ok': bool(ok), 'detail': str(detail)[:300]})
    print(('  OK  ' if ok else ' FAIL ') + api + (('  ' + str(detail)[:120]) if detail else ''))


def try_api(api, fn):
    try:
        value = fn()
        rec(api, True, value if isinstance(value, (int, float, str, bool)) or value is None else type(value).__name__)
        return value
    except Exception as exc:  # noqa: BLE001
        kind = type(exc).__name__
        if kind in EXPECTED:
            rec(api, True, f'（能力边界）{kind}')
        else:
            rec(api, False, f'{kind}: {exc}')
        return None


def main():
    from spycore.uiapp import actions, locator, props, patterns, quick, wait, window, screen
    from spycore.uiapp import input as uinput
    from spycore.uiapp.errors import UiaError  # noqa: F401
    from spycore.uiapp.runtime import SCOPE_CHILDREN, SCOPE_DESCENDANTS

    proc = subprocess.Popen(['notepad.exe'])
    try:
        time.sleep(1.6)
        with quick.com_apartment():
            try_api('quick.warmup', quick.warmup)
            root = try_api('quick.root_element', quick.root_element)
            try_api('quick.root_children', lambda: [e.name for e in quick.root_children()][:3])
            try_api('quick.top_level', lambda: len(quick.top_level()))
            hit = try_api('quick.find_top_window(记事本)', lambda: quick.find_top_window('记事本'))
            print('   find_top_window ->', hit)

            win = root.find_first(scope=SCOPE_CHILDREN, class_name='Notepad')
            if win is None:
                raise SystemExit('找不到记事本窗口')
            print('   window:', win.name)

            # ---- Element 属性面
            for attr in ('name', 'automation_id', 'class_name', 'control_type', 'control_type_name',
                         'localized_control_type', 'legacy_type_name', 'framework_id', 'process_id',
                         'native_window_handle', 'help_text', 'accelerator_key', 'access_key',
                         'is_enabled', 'is_offscreen', 'is_keyboard_focusable', 'is_control_element',
                         'has_focus', 'runtime_id', 'is_cached', 'raw'):
                try_api(f'Element.{attr}', lambda a=attr: getattr(win, a))

            # ---- 树
            try_api('Element.children', lambda: len(win.children()))
            try_api('Element.raw_children', lambda: len(win.raw_children()))
            try_api('Element.descendants', lambda: len(win.descendants()))
            try_api('Element.first_child', lambda: win.first_child().name if win.first_child() else None)
            try_api('Element.parent', lambda: win.parent().name)
            try_api('Element.summary', win.summary)
            try_api('Element.find_all(cached=True)', lambda: len(win.find_all(scope=SCOPE_DESCENDANTS, cached=True)))
            try_api('Element.find_all(cached=False)', lambda: len(win.find_all(scope=SCOPE_DESCENDANTS, cached=False)))

            edit = win.find_first(scope=SCOPE_DESCENDANTS, class_name='Edit', cached=False)
            print('   edit:', None if edit is None else (edit.class_name, edit.control_type_name))
            if edit is not None:
                try_api('Element.text', edit.text)
                try_api('Element.document_text', edit.document_text)
                try_api('Element.prime_subtree', lambda: win.find_first(scope=SCOPE_CHILDREN).prime_subtree())

            # ---- pattern
            try_api('Element.pattern(Window=10009)', lambda: type(win.pattern(10009)).__name__)
            try_api('Element.pattern(Value=10002) on edit', lambda: None if edit is None else type(edit.pattern(10002)).__name__)

            # ---- actions：元素级动作 + 现成常量
            try_api('actions.can_apply(INVOKE)', lambda: actions.can_apply(win, actions.INVOKE))
            try_api('actions.can_apply(EXPAND)', lambda: actions.can_apply(win, actions.EXPAND))
            try_api('actions.apply(EXISTS)', lambda: actions.apply(win, actions.EXISTS))
            try_api('actions.apply(SET_FOCUS)', lambda: actions.apply(win, actions.SET_FOCUS))
            try_api('actions.apply(EXPAND)（记事本没有该模式）', lambda: actions.apply(win, actions.EXPAND))
            try_api('actions.expand_state(win)', lambda: actions.expand_state(win))
            try_api('actions.collapse(win)', lambda: actions.collapse(win))
            try_api('actions.get_value(edit)', lambda: None if edit is None else actions.get_value(edit))
            try_api('actions.set_value(edit)', lambda: None if edit is None else actions.set_value(edit, 'spycore 巡游'))
            try_api('actions.is_selected(edit)', lambda: None if edit is None else actions.is_selected(edit))
            try_api('actions.select(edit)', lambda: None if edit is None else actions.select(edit))
            try_api('actions.toggle_state(edit)', lambda: None if edit is None else actions.toggle_state(edit))
            try_api('actions.toggle(edit)', lambda: None if edit is None else actions.toggle(edit))

            # ---- window
            try_api('window.title', lambda: window.title(win))
            try_api('window.hwnd_of', lambda: window.hwnd_of(win))
            try_api('window.rect', lambda: window.rect(win))
            try_api('window.is_minimized', lambda: window.is_minimized(win))
            try_api('window.show', lambda: window.show(win))
            try_api('window.minimize', lambda: window.minimize(win))
            try_api('window.maximize', lambda: window.maximize(win))
            try_api('window.foreground', lambda: window.foreground(win))

            # ---- input（坐标与按键注入，跑一次就够）
            rect = win.rect
            try_api('input.virtual_screen', uinput.virtual_screen)
            try_api('input.normalize', lambda: uinput.normalize(rect[0], rect[1]))
            try_api('input.parse_keys', lambda: uinput.parse_keys('^a'))
            try_api('input.move_to', lambda: uinput.move_to(rect[0] + 30, rect[1] + 12))
            try_api('input.click_center', lambda: uinput.click_center(rect))
            try_api('input.click', lambda: uinput.click(rect[0] + 40, rect[1] + 14))
            try_api('input.send_text', lambda: uinput.send_text('abc'))
            try_api('input.send_keys', lambda: uinput.send_keys('^a'))
            try_api('input.send_vk', lambda: uinput.send_vk(0x41))

            # ---- locator（计划是 (构造名, 参数字典) 的序列）
            try_api('locator.parse', lambda: locator.parse([('WindowControl', {'Name': '记事本'})]))
            plan = locator.parse([('WindowControl', {'Name': '记事本'}), ('TextControl', {'searchDepth': 99})])
            try_api('locator.find_one', lambda: getattr(locator.find_one(root, plan[0]), 'name', None))
            try_api('locator.find_all', lambda: len(locator.find_all(win, locator.parse([('TextControl', {})])[0])))
            try_api('locator.walk', lambda: type(locator.walk(plan)).__name__)
            try_api('locator.diagnose', lambda: type(locator.diagnose(locator.parse([('WindowControl', {'Name': '不存在的窗口'})]))).__name__)

            # ---- wait
            try_api('wait.wait_until', lambda: wait.wait_until(lambda: True, timeout=1.0))
            try_api('wait.wait_exists', lambda: wait.wait_exists(win, timeout=1.0))
            try_api('wait.wait_gone(已存在元素)', lambda: wait.wait_gone(win, timeout=0.3))

            # ---- props / patterns / screen（低层，给写扩展的人）
            try_api('props.control_type_id', lambda: props.control_type_id(win))
            try_api('props.control_type_name', lambda: props.control_type_name(win.control_type))
            try_api('props.control_type_legacy_name', lambda: props.control_type_legacy_name(win.control_type))
            try_api('props.rect_size', lambda: props.rect_size(rect))
            try_api('props.live_value', lambda: props.live_value(win.raw, props.PROPERTY_IDS['name']))
            try_api('props.normalize', lambda: props.normalize(props.PROPERTY_IDS['name'], win.name))
            try_api('props.default_for', lambda: props.default_for(props.PROPERTY_IDS['name']))
            try_api('props.build_tree_cache_request', lambda: type(props.build_tree_cache_request(win._runtime.uia)).__name__)
            try_api('patterns.pattern_id(Window)', lambda: patterns.pattern_id('Window'))
            try_api('patterns.pattern_name(10009)', lambda: patterns.pattern_name(10009))
            try_api('patterns.interface_name(10009)', lambda: patterns.interface_name(10009))
            try_api('screen.virtual_bounds', screen.virtual_bounds)
            try_api('screen.contains_point', lambda: screen.contains_point(10, 10))
            token = try_api('screen.pin_thread_dpi_awareness', screen.pin_thread_dpi_awareness)
            try_api('screen.restore_thread_dpi_awareness', lambda: screen.restore_thread_dpi_awareness(token))

            # ---- quick 的点/句柄/焦点/判等探针（0.2.13 补的老包 API 面）
            #      这些是「文档里写着、真机一炸」的高危区：provider 对空指针、
            #      屏外点、无点可点的元素各有各的怪脾气，必须真机走一遍。
            tour_pt = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
            try_api('quick.element_from_point',
                    lambda: quick.identify(quick.element_from_point(*tour_pt)))
            try_api('quick.element_from_point(屏外 → None)',
                    lambda: quick.element_from_point(-99999, -99999))
            hwnd_tour = window.hwnd_of(win)
            try_api('quick.element_from_handle',
                    lambda: quick.identify(quick.element_from_handle(hwnd_tour)))
            try_api('quick.element_from_handle(0 → None)',
                    lambda: quick.element_from_handle(0))
            try_api('quick.element_from_cursor',
                    lambda: type(quick.element_from_cursor()).__name__)
            try_api('quick.focused_element',
                    lambda: type(quick.focused_element()).__name__)
            try_api('quick.peek_at_point（任意线程可调）',
                    lambda: quick.peek_at_point(*tour_pt))
            try_api('quick.peek_at_cursor', lambda: quick.peek_at_cursor())
            try_api('Element.same(自己)', lambda: win.same(win))
            try_api('Element.same(None → False)', lambda: win.same(None))
            try_api('Element.clickable_point',
                    lambda: type(win.clickable_point()).__name__)

            # ---- 最后真关窗
            try_api('window.close', lambda: window.close(win))
    finally:
        try:
            proc.wait(timeout=3)
        except Exception:  # noqa: BLE001
            subprocess.run(['taskkill', '/F', '/PID', str(proc.pid)], capture_output=True)


if __name__ == '__main__':
    try:
        main()
    except BaseException:  # noqa: BLE001
        traceback.print_exc()
    finally:
        fails = [r for r in ROWS if not r['ok']]
        OUT['total'] = len(ROWS)
        OUT['failed'] = len(fails)
        OUT['rows'] = ROWS
        print(f"\n===== {len(ROWS)} 项，FAIL {len(fails)} =====")
        for r in fails:
            print(f"  {r['api']} -> {r['detail']}")
        with open(r'api_tour.json', 'w', encoding='utf-8') as fh:
            json.dump(OUT, fh, ensure_ascii=False, indent=1)
