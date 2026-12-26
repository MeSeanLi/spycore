r"""场景级 A/B：不比单个 API，比「用户真要做的那件事」端到端多久。

为什么还要这一件
----------------
`api_ab_sameproc.py` 把 10 个 API 逐个对表，结论是常用读取类基本持平（1.0 上下）。
但「持平」这个结论只对**单次调用**成立。真实脚本干的是：拿窗口 → 读一批属性 →
按名字找控件 → 点它 → 填值。每一环我们可能持平，串起来是不是也持平，得按场景量。

这一件把常用操作包成场景，两个栈在同一进程内逐次交替跑，输出每场景的中位耗时与
比值。判级口径：**比值 ≤0.95 算我们快，≥1.05 算我们慢，中间算持平**，不允许拿
噪声当卖点。

场景清单
--------
| 名字 | 做的事 | 对等性 |
|---|---|---|
| `probe_window` | 按标题拿顶层窗口 + 读 name/class_name/rect | 严格对等 |
| `read_kids` | 读全部直接子级的 name | 严格对等 |
| `find_name` | 从窗口句柄按名字找第一个按钮 | 两边都逼到真搜 |
| `click_invoke` | 按名字找按钮 + 走 Invoke 点击 | 老包 `waitTime=0`，不吃它默认 0.5s 睡眠 |
| `click_physical` | 找按钮 + 发物理点击（SendInput） | 老包 `Click()` 内部写死 0.05s，`waitTime=0` 去不掉 |
| `set_edit` | 找输入框 + 写入文本 | 严格对等 |
| `snapshot_tree` | 整树抓 name/type/rect（默认靶窗，**不带缓存**） | 老包自己递归 `GetChildren` |
| `snapshot_cached` | 同上但走子树缓存（一次 FindAll 带 16 属性） | 老包无对等件，仍是逐节点读 |
| `bulk_live` | 426 元素整窗取 name/type/rect，逐元素实时读 | 老包同一份递归 `GetChildren` |
| `bulk_cached` | 同上但走缓存档（一次 FindAll 带 16 属性） | 老包无对等件 |
| `nav_next_sibling` | 首个子级 → 下一个兄弟（只取一个） | 老包 `GetFirstChildControl().GetNextSiblingControl()` |
| `nav_last_child` | 取最后一个个直接子级 | 老包 `GetLastChildControl()` |

`click_physical` 的差距是**老包自身设计**（动作里夹睡眠），不是我们的封装优势；
报数字时要在同一张表里标明这一点，别混着算。

用法
----
    D:\DoubaoOut\venv-ab2\Scripts\python.exe bench\scenarios.py
    ... --only probe_window,read_kids --rounds 5 --iters 10
    ... --title "无标题 - 记事本" --out D:\DoubaoOut\scenarios.json

前置
----
1. 一个解释器里同时能 import `uiautomation`（老包 2.0.29）和 `spycore`（源码树走
   `PYTHONPATH`）。
2. 动作类场景需要 `bench\action_target.ps1` 起的靶窗（标题 `spycore-action-target`，
   控件 `BTN` / `EDT` / `CHK`）。
3. 机器空载。多 AI 并发时同一次调用能慢 3 倍。
"""

import argparse
import ctypes
import json
import statistics
import sys
import time

import uiautomation as old
from spycore.uiapp import actions, input as sinput, quick

u32 = ctypes.windll.user32

ACTION_TITLE = 'spycore-action-target'
SNAPSHOT_TITLE = '资源监视器'
BULK_TITLE = 'spycore-bulk-target'


class RECT(ctypes.Structure):
    _fields_ = [
        ('left', ctypes.c_long),
        ('top', ctypes.c_long),
        ('right', ctypes.c_long),
        ('bottom', ctypes.c_long),
    ]


def hwnd_of(title, cls=None):
    """找窗口并把最小化的还原——最小化的窗口控件坐标是 (-32000,-32000)，点不了。"""
    hwnd = u32.FindWindowW(cls, title) or u32.FindWindowW(None, title) or 0
    if hwnd and u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)               # SW_RESTORE
        time.sleep(0.3)
    return hwnd


def timed(fn):
    t = time.perf_counter()
    fn()
    return (time.perf_counter() - t) * 1000.0


# ---------------------------------------------------------------- 老包对等件

def old_probe_window(title):
    win = old.WindowControl(searchDepth=1, Name=title)
    if not win.Exists(0, 0):
        raise RuntimeError(f'老包找不到窗口 {title!r}')
    return win.Name, win.ClassName, win.BoundingRectangle


def old_read_kids(hwnd):
    ctrl = old.ControlFromHandle(hwnd)
    return [kid.Name for kid in ctrl.GetChildren()]


def old_find_button(hwnd, name):
    """从窗口句柄按名字找按钮——`Control(Name=)` 只建对象，`Exists(0)` 才真搜。"""
    ctrl = old.ControlFromHandle(hwnd).Control(Name=name, ControlType=old.ControlType.ButtonControl)
    return ctrl if ctrl.Exists(0) else None


def old_click_invoke(hwnd, name):
    # 老包通用 Control 上没有 GetInvokePattern，必须用 ButtonControl 这个子类构造器
    btn = old.ControlFromHandle(hwnd).ButtonControl(Name=name)
    if not btn.Exists(0):
        raise RuntimeError('老包没找到按钮')
    btn.GetInvokePattern().Invoke(waitTime=0)


def old_click_physical(hwnd, name):
    btn = old.ControlFromHandle(hwnd).ButtonControl(Name=name)
    if not btn.Exists(0):
        raise RuntimeError('老包没找到按钮')
    # waitTime=0 也去不掉 Click() 内部写死的 0.05s
    btn.Click(waitTime=0)


def old_set_edit(hwnd, name, text):
    # WinForms TextBox 的 UIA Name 是空串，Name 属性只到 AutomationId 上；两边都按 aid 找
    edit = old.ControlFromHandle(hwnd).EditControl(AutomationId=name)
    if not edit.Exists(0):
        raise RuntimeError('老包没找到输入框')
    edit.GetValuePattern().SetValue(text)


def old_snapshot_tree(title):
    """老包自己递归 GetChildren 抓整树（它没有 FindAll 对等件）。"""
    root = old.WindowControl(searchDepth=1, Name=title)
    if not root.Exists(0, 0):
        raise RuntimeError(f'老包找不到窗口 {title!r}')
    out = []
    stack = [root]
    guard = 0
    while stack and guard < 40000:
        node = stack.pop()
        guard += 1
        out.append((node.Name, node.ControlTypeName, node.BoundingRectangle))
        stack.extend(node.GetChildren())
    return out


# ---------------------------------------------------------------- spycore 对等件

def new_probe_window(title):
    win = quick.window(title)
    if win is None:
        raise RuntimeError(f'spycore 找不到窗口 {title!r}')
    return win.name, win.class_name, win.rect


def new_read_kids(hwnd):
    el = quick.element_from_handle(hwnd)
    return [kid.name for kid in el.children()]


def new_find_button(hwnd, name):
    el = quick.element_from_handle(hwnd)
    return el.find_first(name=name, control_type=50000)  # 50000 = UIA_ButtonControlTypeId


def new_click_invoke(hwnd, name):
    btn = new_find_button(hwnd, name)
    if btn is None:
        raise RuntimeError('spycore 没找到按钮')
    actions.click(btn)


def new_click_physical(hwnd, name):
    btn = new_find_button(hwnd, name)
    if btn is None:
        raise RuntimeError('spycore 没找到按钮')
    pt = btn.clickable_point()
    if pt is None:
        raise RuntimeError('spycore 算不出可点坐标')
    sinput.click(pt[0], pt[1])


def new_set_edit(hwnd, name, text):
    el = quick.element_from_handle(hwnd)
    edit = el.find_first(automation_id=name)   # WinForms TextBox 的 UIA Name 是空串
    if edit is None:
        raise RuntimeError('spycore 没找到输入框')
    actions.set_value(edit, text)


def new_snapshot_tree(title):
    win = quick.window(title)
    if win is None:
        raise RuntimeError(f'spycore 找不到窗口 {title!r}')
    # 与老包「递归 GetChildren + 读属性」严格对等：都不带缓存，逐元素读属性
    nodes = win.descendants(cached=False)
    return [(n.name, n.control_type_name, n.rect) for n in nodes]


def new_bulk_live(title):
    """426 个元素整窗取属性，**逐元素实时读**（与老包那条递归严格对等）。"""
    win = quick.window(title)
    if win is None:
        raise RuntimeError(f'spycore 找不到窗口 {title!r}')
    return [(n.name, n.control_type_name, n.rect) for n in win.descendants(cached=False)]


def new_bulk_cached(title):
    """同一件事走缓存档：一次 FindAll 把 16 个属性一起带回来。"""
    win = quick.window(title)
    if win is None:
        raise RuntimeError(f'spycore 找不到窗口 {title!r}')
    return [(n.name, n.control_type_name, n.rect) for n in win.descendants(cached=True)]


def new_snapshot_cached(title):
    """缓存档：一次 FindAll 把 16 个属性一起带回来（provider 拒绝时返回 None）。"""
    win = quick.window(title)
    if win is None:
        raise RuntimeError(f'spycore 找不到窗口 {title!r}')
    nodes = win.prime_subtree()
    if nodes is None:
        raise RuntimeError('provider 拒绝了子树缓存请求')
    return [(n.name, n.control_type_name, n.rect) for n in nodes]


def old_snapshot_cached(title):
    """老包没有缓存档对等件：它每次读属性都要一次往返，这里用同一份递归。"""
    return old_snapshot_tree(title)


# ---------------------------------------------------------------- 跑

def old_nav_next_sibling(hwnd):
    """老包：先拿首个子级，再走一步兄弟。"""
    first = old.ControlFromHandle(hwnd).GetFirstChildControl()
    if first is None:
        raise RuntimeError('老包没子级')
    sib = first.GetNextSiblingControl()
    return sib.Name if sib is not None else None


def new_nav_next_sibling(hwnd):
    first = quick.element_from_handle(hwnd).first_child()
    if first is None:
        raise RuntimeError('没子级')
    sib = first.next_sibling()
    return sib.name if sib is not None else None


def old_nav_last_child(hwnd):
    last = old.ControlFromHandle(hwnd).GetLastChildControl()
    return last.Name if last is not None else None


def new_nav_last_child(hwnd):
    last = quick.element_from_handle(hwnd).last_child()
    return last.name if last is not None else None


def compare(name, fn_new, fn_old, iters, rounds):
    try:
        for _ in range(5):
            fn_new()
            fn_old()
    except Exception as exc:                  # noqa: BLE001
        print(f'{name:15s} SKIP：{exc}')
        return {'name': name, 'skipped': str(exc)}
    per_round = []
    for _ in range(rounds):
        ns, os_ = [], []
        for _ in range(iters):
            ns.append(timed(fn_new))
            os_.append(timed(fn_old))
        per_round.append((statistics.median(ns), statistics.median(os_)))
    new = statistics.median(x[0] for x in per_round)
    ole = statistics.median(x[1] for x in per_round)
    drift = max(abs(a - b) for a, b in per_round) / max(new, ole) * 100.0
    ratio = new / ole if ole else float('inf')
    verdict = '我们快' if ratio <= 0.95 else ('我们慢' if ratio >= 1.05 else '持平')
    print(f'{name:15s} new {new:8.3f} ms | old {ole:8.3f} ms | new/old {ratio:5.2f}x '
          f'| {verdict} | 轮间漂移 {drift:4.1f}%')
    return {'name': name, 'new_ms': new, 'old_ms': ole, 'ratio': ratio,
            'verdict': verdict, 'drift_pct': drift}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--title', default=ACTION_TITLE, help='动作靶窗标题')
    ap.add_argument('--snapshot-title', default=SNAPSHOT_TITLE, help='整树场景靶窗标题')
    ap.add_argument('--bulk-title', default=BULK_TITLE, help='批量场景靶窗标题')
    ap.add_argument('--iters', type=int, default=8)
    ap.add_argument('--rounds', type=int, default=4)
    ap.add_argument('--only', default='', help='逗号分隔的场景名')
    ap.add_argument('--out', default='', help='把结果 JSON 写到这个路径')
    args = ap.parse_args(argv)

    act = hwnd_of(args.title)
    snap = hwnd_of(args.snapshot_title, 'WdcWindow') or hwnd_of(args.snapshot_title)
    bulk = hwnd_of(args.bulk_title)
    if not act:
        print(f'靶窗 {args.title!r} 没开：先跑 powershell -File bench\\action_target.ps1')
    if not snap:
        print(f'整树靶窗 {args.snapshot_title!r} 没开：整树场景会 SKIP')

    catalog = {
        'probe_window': (lambda: new_probe_window(args.title),
                         lambda: old_probe_window(args.title)),
        'read_kids': (lambda: new_read_kids(act), lambda: old_read_kids(act)),
        'find_name': (lambda: new_find_button(act, 'BTN'),
                      lambda: old_find_button(act, 'BTN')),
        'click_invoke': (lambda: new_click_invoke(act, 'BTN'),
                         lambda: old_click_invoke(act, 'BTN')),
        'click_physical': (lambda: new_click_physical(act, 'BTN'),
                           lambda: old_click_physical(act, 'BTN')),
        'set_edit': (lambda: new_set_edit(act, 'EDT', 'x'),
                     lambda: old_set_edit(act, 'EDT', 'x')),
        'snapshot_tree': (lambda: new_snapshot_tree(args.snapshot_title),
                          lambda: old_snapshot_tree(args.snapshot_title)),
        'snapshot_cached': (lambda: new_snapshot_cached(args.snapshot_title),
                            lambda: old_snapshot_cached(args.snapshot_title)),
        'bulk_live': (lambda: new_bulk_live(args.bulk_title),
                      lambda: old_snapshot_tree(args.bulk_title)),
        'bulk_cached': (lambda: new_bulk_cached(args.bulk_title),
                        lambda: old_snapshot_tree(args.bulk_title)),
        'nav_next_sibling': (lambda: new_nav_next_sibling(bulk),
                             lambda: old_nav_next_sibling(bulk)),
        'nav_last_child': (lambda: new_nav_last_child(bulk),
                           lambda: old_nav_last_child(bulk)),
    }
    only = [s for s in args.only.split(',') if s]
    results = []
    for name, (fn_new, fn_old) in catalog.items():
        if only and name not in only:
            continue
        if name in ('read_kids', 'find_name', 'click_invoke', 'click_physical', 'set_edit') and not act:
            results.append({'name': name, 'skipped': '靶窗没开'})
            continue
        if name in ('bulk_live', 'bulk_cached', 'nav_next_sibling', 'nav_last_child') and not bulk:
            results.append({'name': name, 'skipped': '批量靶窗没开（bench\\bulk_target.ps1）'})
            continue
        if name in ('snapshot_tree', 'snapshot_cached') and not snap:
            results.append({'name': name, 'skipped': '整树靶窗没开'})
            continue
        results.append(compare(name, fn_new, fn_old, args.iters, args.rounds))

    payload = {'kind': 'scenarios', 'title': args.title,
               'snapshot_title': args.snapshot_title,
               'iters': args.iters, 'rounds': args.rounds,
               'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'results': results}
    line = json.dumps(payload, ensure_ascii=False)
    if args.out:
        with open(args.out, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(line + '\n')
    print(line)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
