# -*- coding: utf-8 -*-
"""常用操作逐个过一遍（同机、交替、同口径）：本层 vs uiautomation 2.0.29。

覆盖还没单独量过的几项：单属性读、子级枚举、屏幕取元素、键入、截图。

口径约定：
- 两个栈交替跑，每轮每项取多次的**中位**，最后看轮中位。
- 老包 `waitTime` 打 0（不然每次动作先睡 500 ms），`SetGlobalSearchTimeout` 不动。
- 比值 = new / old，<1 是本层更快。
- 机器是否空载会影响绝对值（本机多 AI 并发时同一次调用可慢 3 倍），
  所以只看**同一轮内的比值**，跨机器比绝对值没意义。

用法：
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe bench\\micro_common.py --rounds 3 --out D:\\DoubaoOut\\micro_common.json
    ... --stack new / --stack old 单独跑一侧
"""
from __future__ import annotations

import argparse
import json
import statistics
import time

TARGET_TITLE = 'spycore-action-target'
REPS = {
    'get_name': 40,
    'get_rect': 40,
    'get_iface': 20,
    'children': 5,
    'from_point': 20,
    'send_keys': 8,
    'grab': 5,
}


def _time(fn, reps):
    out = []
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t0) * 1000.0)
    return out


def run_new():
    from spycore.uiapp import capture, input as I, quick
    from spycore.uiapp.patterns import PATTERN_IDS
    from spycore.uiapp.runtime import SCOPE_CHILDREN

    quick.warmup()
    win = quick.root_element().find_first(scope=SCOPE_CHILDREN, name=TARGET_TITLE)
    if win is None:
        raise SystemExit('靶窗没起：先跑 bench/action_target.ps1')
    btn = win.find_first(scope=SCOPE_CHILDREN, automation_id='BTN')
    edt = win.find_first(scope=SCOPE_CHILDREN, automation_id='EDT')
    left, top, right, bottom = btn.rect
    cx, cy = (left + right) // 2, (top + bottom) // 2

    res = {}
    res['get_name'] = _time(lambda: btn.name, REPS['get_name'])
    res['get_rect'] = _time(lambda: btn.rect, REPS['get_rect'])
    res['get_iface'] = _time(lambda: btn.pattern(PATTERN_IDS['Invoke']), REPS['get_iface'])
    res['children'] = _time(lambda: win.children(), REPS['children'])
    res['from_point'] = _time(lambda: quick.element_from_point(cx, cy), REPS['from_point'])

    def typing():
        I.click_center(edt.rect)
        I.send_text('abcdefghij')

    res['send_keys'] = _time(typing, REPS['send_keys'])
    # 同区域：老包 CaptureToImage 只截控件矩形，这里必须给同一矩形，否则不是同一件事
    res['grab'] = _time(lambda: capture.grab(btn.rect), REPS['grab'])
    return res


def run_old():
    import uiautomation as auto

    auto.uiautomation.SetGlobalSearchTimeout(2)
    win = auto.WindowControl(searchDepth=1, Name=TARGET_TITLE)
    if not win.Exists(0, 0):
        raise SystemExit('靶窗没起：先跑 bench/action_target.ps1')
    btn = win.ButtonControl(AutomationId='BTN')
    edt = win.EditControl(AutomationId='EDT')
    rect = btn.BoundingRectangle
    cx, cy = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2

    res = {}
    res['get_name'] = _time(lambda: btn.Name, REPS['get_name'])
    res['get_rect'] = _time(lambda: btn.BoundingRectangle, REPS['get_rect'])
    res['get_iface'] = _time(lambda: btn.GetInvokePattern(), REPS['get_iface'])
    res['children'] = _time(lambda: win.GetChildren(), REPS['children'])
    res['from_point'] = _time(lambda: auto.ControlFromPoint(cx, cy), REPS['from_point'])

    def typing():
        edt.Click(waitTime=0)
        edt.SendKeys('abcdefghij', waitTime=0)

    res['send_keys'] = _time(typing, REPS['send_keys'])

    def grab():
        # 老包没有独立截图模块，最接近的是控件截图落盘；这里量内存版（有就用）
        btn.CaptureToImage(r'D:\DoubaoOut\_old_grab.png')

    res['grab'] = _time(grab, REPS['grab'])
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=3)
    ap.add_argument('--out', default='')
    ap.add_argument('--stack', choices=['new', 'old'], default='')
    ap.add_argument('--only', default='', help='只跑指定的项，逗号分隔')
    args = ap.parse_args()

    keys = [k for k in REPS if not args.only or k in args.only.split(',')]
    table = {'new': {k: [] for k in keys}, 'old': {k: [] for k in keys}}
    rounds = []
    for r in range(args.rounds):
        row = {}
        order = ['new', 'old'] if r % 2 == 0 else ['old', 'new']
        for who in order:
            if args.stack and who != args.stack:
                continue
            got = run_new() if who == 'new' else run_old()
            for k, vals in got.items():
                if k not in table[who]:          # --only 之外的项直接跳过
                    continue
                table[who][k].append(statistics.median(vals))
                row[f'{who}.{k}'] = round(statistics.median(vals), 3)
        rounds.append(row)
        print('round', r + 1, json.dumps(row, ensure_ascii=False))

    summary = {}
    for k in keys:
        n = statistics.median(table['new'][k]) if table['new'][k] else None
        o = statistics.median(table['old'][k]) if table['old'][k] else None
        ratio = round(n / o, 3) if (n and o) else None
        summary[k] = {'new_ms': round(n, 3) if n else None,
                      'old_ms': round(o, 3) if o else None,
                      'ratio': ratio,
                      'verdict': '' if ratio is None else ('更快' if ratio < 0.9 else ('持平' if ratio <= 1.1 else '更慢'))}
    print('\n%-12s %10s %10s %8s %s' % ('item', 'new_ms', 'old_ms', 'ratio', 'verdict'))
    for k, v in summary.items():
        print('%-12s %10s %10s %8s %s' % (k, v['new_ms'], v['old_ms'], v['ratio'], v['verdict']))

    if args.out:
        with open(args.out, 'w', encoding='utf-8') as fh:
            json.dump({'rounds': rounds, 'summary': summary}, fh, ensure_ascii=False, indent=2)
        print('saved', args.out)


if __name__ == '__main__':
    main()
