# -*- coding: utf-8 -*-
r"""冷启动可达时间：从「脚本开始跑」到「手里拿到一个能点的按钮句柄」要多久。

这是用户真正体感的那段时间——脚本一启动，先 import、再找窗口、再找控件，
然后才轮到第一条动作。桌面上窗口越多、进程越杂，这段时间越难看。

口径：
- ``proc_ms``：父进程测的子进程墙钟（含解释器启动，两边一样，公平）
- 栈内四段：import / warmup / 找窗口 / 找控件，各自单独计时

跑法（每条 5 次，交替跑，取中位）：
    python bench/startup_latency.py --stack new --out ...
    python bench/startup_latency.py --stack old --out ...
"""
import argparse
import json
import time

T0 = time.perf_counter()   # 必须在 import 任何栈之前


def build_new(window, aid, warmup=True):
    t = time.perf_counter()
    from spycore.uiapp import quick
    from spycore.uiapp.runtime import SCOPE_CHILDREN
    import_ms = (time.perf_counter() - t) * 1000

    t = time.perf_counter()
    quick.com_apartment()
    if warmup:
        quick.warmup()
    warm_ms = (time.perf_counter() - t) * 1000

    t = time.perf_counter()
    root = quick.root_element()
    win = root.find_first(scope=SCOPE_CHILDREN, name=window)
    findwin_ms = (time.perf_counter() - t) * 1000
    if win is None:
        raise SystemExit('新栈：找不到靶窗口')

    t = time.perf_counter()
    btn = win.find_first(scope=SCOPE_CHILDREN, automation_id=aid)
    findctl_ms = (time.perf_counter() - t) * 1000
    if btn is None:
        raise SystemExit('新栈：找不到靶控件')
    return import_ms, warm_ms, findwin_ms, findctl_ms, btn


def build_old(window, aid, nowait=True):
    t = time.perf_counter()
    import uiautomation as auto
    import_ms = (time.perf_counter() - t) * 1000

    t = time.perf_counter()
    auto.SetGlobalSearchTimeout(10)
    warm_ms = (time.perf_counter() - t) * 1000

    # 注意：老包的构造函数只是登记搜索条件，真正的搜索发生在 Exists()，
    # 所以「找窗口 / 找控件」两段必须把 Exists 一起圈进计时，否则会量出 0.0 ms。
    t = time.perf_counter()
    win = auto.WindowControl(searchDepth=1, Name=window)
    ok = win.Exists(0, 0)
    findwin_ms = (time.perf_counter() - t) * 1000
    if not ok:
        raise SystemExit('老栈：找不到靶窗口')

    t = time.perf_counter()
    btn = auto.ButtonControl(searchFromControl=win, AutomationId=aid)
    ok = btn.Exists(0, 0)
    findctl_ms = (time.perf_counter() - t) * 1000
    if not ok:
        raise SystemExit('老栈：找不到靶控件')
    return import_ms, warm_ms, findwin_ms, findctl_ms, btn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stack', choices=('new', 'old'), required=True)
    ap.add_argument('--out', default='')
    ap.add_argument('--window', default='spycore-action-target')
    ap.add_argument('--aid', default='BTN')
    ap.add_argument('--no-warmup', action='store_true',
                    help='新栈不调 quick.warmup()：量「库的最短路径」而不是「预投资后的路径」')
    a = ap.parse_args()

    if a.stack == 'new':
        im, wm, fw, fc, ctl = build_new(a.window, a.aid, warmup=not a.no_warmup)
    else:
        im, wm, fw, fc, ctl = build_old(a.window, a.aid)

    total = (time.perf_counter() - T0) * 1000
    rep = {'stack': a.stack, 'warmup': not a.no_warmup, 'import_ms': round(im, 1),
           'warmup_ms': round(wm, 1),
           'find_window_ms': round(fw, 1), 'find_control_ms': round(fc, 1),
           'stack_total_ms': round(total, 1)}
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as fh:
            json.dump(rep, fh, ensure_ascii=False)
    print(json.dumps(rep, ensure_ascii=False))


if __name__ == '__main__':
    main()
