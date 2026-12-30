# -*- coding: utf-8 -*-
r"""单点微基准：只量 'Invoke 调用本身'，剥掉轮询与建树干扰。

120 次调用、每次间隔 20 ms（避免背靠背把消息队列堆满），报中位/p90/p99。
两栈各自在干净 venv 里跑，驱动脚本交替多轮，抵消负载漂移。
"""
import argparse
import json
import statistics as st
import time

WINDOW = 'spycore-action-target'
AID = 'BTN'
N = 120
GAP = 0.02


def api_new():
    from spycore.uiapp import actions, quick
    from spycore.uiapp.runtime import SCOPE_CHILDREN
    quick.com_apartment()
    quick.warmup()
    win = quick.root_element().find_first(scope=SCOPE_CHILDREN, name=WINDOW)
    if win is None:
        raise SystemExit('新栈：找不到靶窗口')
    btn = win.find_first(scope=SCOPE_CHILDREN, automation_id=AID)
    if btn is None:
        raise SystemExit('新栈：找不到靶控件')
    return lambda: actions.apply(btn, actions.INVOKE)


def api_old():
    import uiautomation as auto
    auto.SetGlobalSearchTimeout(10)
    win = auto.WindowControl(searchDepth=1, Name=WINDOW)
    if not win.Exists(0, 0):
        raise SystemExit('老栈：找不到靶窗口')
    btn = auto.ButtonControl(searchFromControl=win, AutomationId=AID)
    if not btn.Exists(0, 0):
        raise SystemExit('老栈：找不到靶控件')
    pat = btn.GetInvokePattern()
    return lambda: pat.Invoke(waitTime=0)


def pct(vals, q):
    s = sorted(vals)
    if not s:
        return None
    i = min(len(s) - 1, int(round(q * (len(s) - 1))))
    return round(s[i], 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stack', choices=('new', 'old'), required=True)
    ap.add_argument('--n', type=int, default=N)
    ap.add_argument('--gap', type=float, default=GAP)
    a = ap.parse_args()

    invoke = api_new() if a.stack == 'new' else api_old()
    time.sleep(0.3)
    vals = []
    for _ in range(a.n):
        time.sleep(a.gap)
        t = time.perf_counter()
        invoke()
        vals.append((time.perf_counter() - t) * 1000)
    rep = {'stack': a.stack, 'n': len(vals),
           'median': round(st.median(vals), 3),
           'mean': round(st.fmean(vals), 3),
           'p10': pct(vals, 0.10), 'p90': pct(vals, 0.90), 'p99': pct(vals, 0.99),
           'min': round(min(vals), 3), 'max': round(max(vals), 3)}
    print(json.dumps(rep, ensure_ascii=False))


if __name__ == '__main__':
    main()
