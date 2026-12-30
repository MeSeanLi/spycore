# -*- coding: utf-8 -*-
"""核对「鼠标点击」两侧是不是同一件事：点完光标有没有真的落到按钮中心。

不核对就报 1.5 ms vs 107 ms 是危险的——万一我们只是发了窗口消息而没动光标，
那是偷工，不是快。这里读 GetCursorPos 前后对比，并核对按钮计数是否推进。
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import time

WINDOW = 'spycore-action-target'
BTN = 'BTN'
COUNT = 'COUNT'


def cursor():
    p = wt.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def run_new(force_point=False):
    from spycore.uiapp import actions, quick
    from spycore.uiapp.runtime import SCOPE_CHILDREN
    quick.com_apartment()
    quick.warmup()
    win = quick.root_element().find_first(scope=SCOPE_CHILDREN, name=WINDOW)
    btn = win.find_first(scope=SCOPE_CHILDREN, automation_id=BTN)
    lbl = win.find_first(scope=SCOPE_CHILDREN, automation_id=COUNT)
    rect = btn.rect
    center = ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)

    ctypes.windll.user32.SetCursorPos(center[0] - 200, center[1] - 120)
    time.sleep(0.15)
    before = cursor()
    base = int(lbl.name or 0)
    t = time.perf_counter()
    if force_point:
        # 强制走坐标路：等价于老包的「移动光标 + 点」，口径才可比
        from spycore.uiapp import input as uinput
        uinput.click_center(rect)
        used = 'point'
    else:
        used = actions.apply(btn, actions.CLICK)
    ms = (time.perf_counter() - t) * 1000
    after = cursor()
    time.sleep(0.25)
    return {'path': str(used), 'ms': round(ms, 2), 'center': center,
            'before': before, 'after': after,
            'cursor_moved_to_center': after == center,
            'count_advanced': int(lbl.name or 0) - base}


def run_old():
    import uiautomation as auto
    auto.SetGlobalSearchTimeout(10)
    win = auto.WindowControl(searchDepth=1, Name=WINDOW)
    btn = auto.ButtonControl(searchFromControl=win, AutomationId=BTN)
    lbl = auto.TextControl(searchFromControl=win, AutomationId=COUNT)
    r = btn.BoundingRectangle
    center = ((r.left + r.right) // 2, (r.top + r.bottom) // 2)

    ctypes.windll.user32.SetCursorPos(center[0] - 200, center[1] - 120)
    time.sleep(0.15)
    before = cursor()
    base = int(lbl.Name or 0)
    t = time.perf_counter()
    btn.Click(waitTime=0)
    ms = (time.perf_counter() - t) * 1000
    after = cursor()
    time.sleep(0.25)
    return {'path': 'Control.Click', 'ms': round(ms, 2), 'center': center,
            'before': before, 'after': after,
            'cursor_moved_to_center': after == center,
            'count_advanced': int(lbl.Name or 0) - base}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stack', choices=('new', 'old'), required=True)
    ap.add_argument('--force-point', action='store_true',
                    help='新栈强制走坐标路（移动光标），与老包 Click 同口径')
    a = ap.parse_args()
    rep = run_new(a.force_point) if a.stack == 'new' else run_old()
    rep['stack'] = a.stack
    print(json.dumps(rep, ensure_ascii=False))


if __name__ == '__main__':
    main()

