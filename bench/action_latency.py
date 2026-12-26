# -*- coding: utf-8 -*-
r"""动作层可达时间基准：点一次控件要多久、写一次值要多久、以及「动作后立刻读状态」多贵。

靶子是 `bench/action_target.ps1`（WinForms，控件都是真 UIA 元素，动作生效可验证）：

    起靶： powershell.exe -ExecutionPolicy Bypass -File D:\ControlCatcher\bench\action_target.ps1
    跑：   $env:PYTHONPATH='D:\ControlCatcher'
           D:\ControlCatcher\.venv\Scripts\python.exe bench\action_latency.py --stack new --out D:\DoubaoOut\act_new.json
           D:\DoubaoOut\venv-orig\Scripts\python.exe   bench\action_latency.py --stack old --out D:\DoubaoOut\act_old.json

为什么要有它：建树/属性读只覆盖「看」，真正用 UIA 干活还有「动」——Invoke / Toggle / SetValue /
鼠标点击。UIA 的 Invoke 是**异步**的（调用返回不代表动作做完），所以每个场景都分两个数：

- `*_call`：动作调用本身的墙钟（发出了多久返回）
- `*_verify`：从调用开始到**在界面上看见结果**的墙钟（轮询到生效）

只报前者会把「异步发出」误当成「动作完成」，那是另一种假绿。

量之前确认机器空载（多 AI 并发时数字会翻倍，见经验 uia-timing-needs-idle-machine）。

**小样本会造出假落后（2026-12-27 实测反例）**：本脚本每场景只有 8 个样本，
``invoke_verify.call_ms`` 一度给出 new 1.394 vs old 1.031（1.35x，像落后 35%）。
改用 ``bench/micro_invoke.py`` 打 120 次 × 3 轮交替后回到
new 1.495 vs old 1.512 = **0.99x（持平）**，逐轮中位 0.993/1.495/1.556 与
1.493/1.514/1.512 —— 说明那 0.36 ms 差全是轮内抖动。
结论：本表适合看「量级与有无」，别拿单场景 8 样本去下「谁慢」的判词。
"""
import argparse
import json
import statistics
import time

WINDOW = 'spycore-action-target'
BTN_AID = 'BTN'
CHK_AID = 'CHK'
EDT_AID = 'EDT'
COUNT_AID = 'COUNT'
POLL_TIMEOUT = 3.0


def median(vals):
    return statistics.median(vals) if vals else float('nan')


# ---------------------------------------------------------------- 新栈适配
def build_new():
    from spycore.uiapp import actions, quick
    from spycore.uiapp.runtime import SCOPE_CHILDREN

    quick.com_apartment()
    quick.warmup()
    root = quick.root_element()
    win = root.find_first(scope=SCOPE_CHILDREN, name=WINDOW)
    if win is None:
        raise SystemExit('新栈：找不到靶窗口，先起 bench/action_target.ps1')
    btn = win.find_first(scope=SCOPE_CHILDREN, automation_id=BTN_AID)
    chk = win.find_first(scope=SCOPE_CHILDREN, automation_id=CHK_AID)
    edt = win.find_first(scope=SCOPE_CHILDREN, automation_id=EDT_AID)
    lbl = win.find_first(scope=SCOPE_CHILDREN, automation_id=COUNT_AID)
    if None in (btn, chk, edt, lbl):
        raise SystemExit('新栈：靶控件不全')

    return {
        'count': lambda: int(lbl.name or 0),
        'invoke': lambda: actions.apply(btn, actions.INVOKE),
        'toggle': lambda: actions.toggle(chk),
        'toggle_state': lambda: actions.toggle_state(chk),
        'set_value': lambda s: actions.set_value(edt, s),
        'get_value': lambda: actions.get_value(edt),
        'click': lambda: actions.apply(btn, actions.CLICK),
        'close': lambda: quick.drop_thread_runtime(),
    }


# ---------------------------------------------------------------- 老栈适配
def build_old(nowait=False):
    """老包对照。注意：uiautomation 的每个动作（Invoke/Toggle/SetValue/Click）末尾都
    `time.sleep(waitTime)`，waitTime 默认 OPERATION_WAIT_TIME = 0.5 s。所以老包有两个口径：

    - 开箱即用（nowait=False）：每次动作 = 真实 COM 往返 + 硬睡 500 ms
    - 调参（nowait=True，waitTime=0）：只剩真实 COM 往返，是「老包的极限」
    """
    import uiautomation as auto

    wt = 0.0 if nowait else None  # None = 用老包默认的 0.5 s
    auto.SetGlobalSearchTimeout(10)
    win = auto.WindowControl(searchDepth=1, Name=WINDOW)
    if not win.Exists(0, 0):
        raise SystemExit('老栈：找不到靶窗口，先起 bench/action_target.ps1')
    btn = auto.ButtonControl(searchFromControl=win, AutomationId=BTN_AID)
    chk = auto.CheckBoxControl(searchFromControl=win, AutomationId=CHK_AID)
    edt = auto.EditControl(searchFromControl=win, AutomationId=EDT_AID)
    lbl = auto.TextControl(searchFromControl=win, AutomationId=COUNT_AID)
    for c, n in ((btn, 'BTN'), (chk, 'CHK'), (edt, 'EDT'), (lbl, 'COUNT')):
        if not c.Exists(0, 0):
            raise SystemExit(f'老栈：靶控件 {n} 不存在')

    def _kw():
        return {'waitTime': wt} if wt is not None else {}

    return {
        'count': lambda: int(lbl.Name or 0),
        'invoke': lambda: btn.GetInvokePattern().Invoke(**_kw()),
        'toggle': lambda: chk.GetTogglePattern().Toggle(**_kw()),
        'toggle_state': lambda: int(chk.GetTogglePattern().ToggleState),
        'set_value': lambda s: edt.GetValuePattern().SetValue(s, **_kw()),
        'get_value': lambda: edt.GetValuePattern().Value or '',
        'click': lambda: btn.Click(**_kw()),
        'close': lambda: None,
    }


# ---------------------------------------------------------------- 场景
def wait_until(fn, ok, timeout=POLL_TIMEOUT):
    """轮询到条件成立，返回 (耗时秒, 轮询次数)；超时返回 (-1, 次数)。"""
    t0 = time.perf_counter()
    n = 0
    while True:
        n += 1
        if ok(fn()):
            return time.perf_counter() - t0, n
        if time.perf_counter() - t0 > timeout:
            return -1.0, n


def run(api, iters):
    out = {}

    # 1. Invoke 调用本身（连续 20 次背靠背，不等生效）
    base = api['count']()
    ts = []
    for _ in range(iters):
        t = time.perf_counter()
        api['invoke']()
        ts.append((time.perf_counter() - t) * 1000)
    dt, n = wait_until(api['count'], lambda v: v >= base + iters)
    out['invoke_call'] = {'ms': median(ts), 'iters': iters,
                          'burst_verify_ms': dt * 1000 if dt >= 0 else None,
                          'burst_polls': n, 'advanced': api['count']() - base}

    # 2. 单次 Invoke + 确认生效（这就是「点一下到看见结果」）
    call_ms, verify_ms = [], []
    for _ in range(8):
        time.sleep(0.05)
        base = api['count']()
        t = time.perf_counter()
        api['invoke']()
        call_ms.append((time.perf_counter() - t) * 1000)
        dt, _ = wait_until(api['count'], lambda v, b=base: v > b)
        verify_ms.append(dt * 1000 if dt >= 0 else float('nan'))
    out['invoke_verify'] = {'call_ms': median(call_ms), 'verify_ms': median(verify_ms),
                            'iters': 8}

    # 3. 间断调用（每次间隔 100 ms）：看有没有「第一次冷、后面热」的差别
    gap_call, gap_verify = [], []
    for _ in range(4):
        time.sleep(0.1)
        base = api['count']()
        t = time.perf_counter()
        api['invoke']()
        gap_call.append((time.perf_counter() - t) * 1000)
        dt, _ = wait_until(api['count'], lambda v, b=base: v > b)
        gap_verify.append(dt * 1000 if dt >= 0 else float('nan'))
    out['invoke_gap100'] = {'call_ms': median(gap_call), 'verify_ms': median(gap_verify),
                            'iters': 4}

    # 4. Toggle + 确认翻转
    call_ms, verify_ms = [], []
    for _ in range(8):
        time.sleep(0.03)
        base = api['toggle_state']()
        t = time.perf_counter()
        api['toggle']()
        call_ms.append((time.perf_counter() - t) * 1000)
        dt, _ = wait_until(api['toggle_state'], lambda v, b=base: v != b)
        verify_ms.append(dt * 1000 if dt >= 0 else float('nan'))
    out['toggle_verify'] = {'call_ms': median(call_ms), 'verify_ms': median(verify_ms),
                            'iters': 8}

    # 5. SetValue + 读回确认
    call_ms, verify_ms = [], []
    for i in range(8):
        time.sleep(0.03)
        text = f'v{i}'
        t = time.perf_counter()
        api['set_value'](text)
        call_ms.append((time.perf_counter() - t) * 1000)
        dt, _ = wait_until(api['get_value'], lambda v, s=text: v == s)
        verify_ms.append(dt * 1000 if dt >= 0 else float('nan'))
    out['setvalue_verify'] = {'call_ms': median(call_ms), 'verify_ms': median(verify_ms),
                              'iters': 8}

    # 6. 动作后立刻读状态（Toggle 之后马上读，不等生效）——RPA 里最常见的组合
    lat = []
    for _ in range(8):
        time.sleep(0.03)
        t = time.perf_counter()
        api['toggle']()
        api['toggle_state']()
        lat.append((time.perf_counter() - t) * 1000)
    out['toggle_then_read'] = {'ms': median(lat), 'iters': 8}

    # 7. 真实鼠标点击按钮中心 + 确认生效（会移动物理光标）
    time.sleep(0.2)
    call_ms, verify_ms = [], []
    for _ in range(5):
        time.sleep(0.05)
        base = api['count']()
        t = time.perf_counter()
        api['click']()
        call_ms.append((time.perf_counter() - t) * 1000)
        dt, _ = wait_until(api['count'], lambda v, b=base: v > b)
        verify_ms.append(dt * 1000 if dt >= 0 else float('nan'))
    out['mouse_click'] = {'call_ms': median(call_ms), 'verify_ms': median(verify_ms),
                          'iters': 5}

    api['close']()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stack', choices=('new', 'old'), required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--rounds', type=int, default=3)
    ap.add_argument('--iters', type=int, default=20)
    ap.add_argument('--old-nowait', action='store_true',
                    help='老包传 waitTime=0（对标「老包极限」，不睡那 500 ms）')
    args = ap.parse_args()

    api = build_new() if args.stack == 'new' else build_old(args.old_nowait)

    per_round = []
    for i in range(args.rounds):
        per_round.append(run(api, args.iters))
        print(f'-- round {i + 1}/{args.rounds} 完成', flush=True)

    keys = per_round[0].keys()
    summary = {}
    for k in keys:
        fields = {}
        for f in per_round[0][k]:
            vals = [r[k][f] for r in per_round if isinstance(r[k][f], (int, float))]
            fields[f] = median(vals) if f not in ('burst_polls', 'advanced', 'iters') else vals[-1]
        summary[k] = fields

    print(f"{'场景':22s} {'call/ms':>9s} {'verify/ms':>10s}")
    for k, f in summary.items():
        call = f.get('call_ms', f.get('ms'))
        verify = f.get('verify_ms')
        print(f'{k:22s} {call:9.3f} ' + (f'{verify:10.3f}' if verify is not None else f'{"-":>10s}'))
    if 'invoke_call' in summary:
        print(f"  背靠背 {args.iters} 次后一次轮询确认："
              f"{summary['invoke_call']['burst_verify_ms']:.1f} ms，"
              f"轮询 {summary['invoke_call']['burst_polls']} 次，"
              f"计数推进 {summary['invoke_call']['advanced']}")

    with open(args.out, 'w', encoding='utf-8') as fh:
        json.dump({'stack': args.stack, 'window': WINDOW,
                   'old_nowait': bool(args.old_nowait), 'rounds': per_round,
                   'summary': summary}, fh, ensure_ascii=False, indent=2)
    print('JSON ->', args.out)


if __name__ == '__main__':
    main()
