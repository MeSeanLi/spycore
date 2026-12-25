# -*- coding: utf-8 -*-
r"""NewUIA(spycore) vs 老包(uiautomation 2.0.29) 库级同口径 A/B。

只测「一个用包的人真会调的 API」，不测 ControlCatcher 的界面。
两栈各跑一个独立进程，输出 JSON，再由 merge_ab.py 合成表。

跑法（必须空载，关掉 GCS/门禁/其它探针）：
  cd D:\ControlCatcher
  $env:PYTHONPATH='D:\ControlCatcher'; $env:PYTHONUTF8='1'
  D:\ControlCatcher\.venv\Scripts\python.exe bench\bench_ab.py --stack new --window 资源监视器 --out D:\DoubaoOut\bench_new.json
  D:\DoubaoOut\venv-orig\Scripts\python.exe bench\bench_ab.py --stack old --window 资源监视器 --out D:\DoubaoOut\bench_old.json

测量项（同逻辑、同目标、同轮次）：
  S1 冷启动到拿到桌面 root            S2 桌面 → 按名找顶层窗口
  S3 取一个窗口的直接子级              S4 整树建树 + 逐节点读属性
  S5 单属性 live 读 ×16                S6 连续 100 次属性读（热）
  S7 间隔 100 ms 的 10 次属性读（冷/间断）
  S8 在已建树里按名字找一个后代
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

# 16 个标准属性（pid → 名字），两栈用同一份；标签按老包 PropertyId 权威值逐条核对过
PIDS = [
    (30000, 'runtime_id'), (30001, 'rect'), (30002, 'process_id'),
    (30003, 'control_type'), (30004, 'localized_control_type'),
    (30005, 'name'), (30006, 'accelerator_key'),
    (30007, 'access_key'), (30008, 'has_focus'),
    (30009, 'is_keyboard_focusable'), (30010, 'is_enabled'),
    (30011, 'automation_id'), (30012, 'class_name'),
    (30013, 'help_text'), (30022, 'is_offscreen'),
    (30024, 'framework_id'),
]


def _now():
    return time.perf_counter()


def _ms(t0):
    return round((_now() - t0) * 1000.0, 3)


# ---------------------------------------------------------------- 新栈
class NewStack:
    name = 'new'

    def __init__(self):
        from spycore.uiapp.runtime import thread_runtime
        self.rt = thread_runtime()

    def root(self):
        from spycore.uiapp.quick import root_element
        return root_element()

    def find_window(self, title):
        """惯用法：桌面子级里按 Name 找（单次 FindFirst，不全枚举）。"""
        from spycore.uiapp.element import SCOPE_CHILDREN
        return self.root().find_first(scope=SCOPE_CHILDREN, name=title)

    def children(self, el):
        return list(el.children())

    def name_of(self, el):
        return el.name

    def prop(self, el, pid):
        from spycore.uiapp.props import live_value
        return live_value(el.raw, pid)

    def tree(self, el):
        from spycore.uiapi.walk import build_tree
        node, ok = build_tree(el, cached=True)
        nodes = [node] + list(node.iter_descendants())
        return ok, nodes

    def label_of(self, node):
        return getattr(node, 'name', '') or ''


# ---------------------------------------------------------------- 老栈
class OldStack:
    name = 'old'

    def __init__(self):
        import uiautomation as auto
        self.auto = auto
        auto.SetGlobalSearchTimeout(3)

    def root(self):
        return self.auto.GetRootControl()

    def find_window(self, title):
        """惯用法：WindowControl(Name=...) + Exists 强制解析（对象本身是惰性的）。"""
        w = self.auto.WindowControl(Name=title, searchDepth=1)
        w.Exists(maxSearchSeconds=3)
        return w

    def children(self, el):
        return el.GetChildren()

    def name_of(self, el):
        return el.Name

    def prop(self, el, pid):
        return el.GetPropertyValue(pid)

    def tree(self, el):
        # 与 spycore build_tree 同逻辑：先序、逐节点取 7 项属性、不缓存
        nodes = []
        stack = [(el, 0)]
        PIDS7 = (30000, 30003, 30005, 30011, 30012, 30001, 30022)
        while stack:
            cur, depth = stack.pop()
            try:
                kids = cur.GetChildren()
            except Exception:
                kids = []
            rec = {'depth': depth, 'kids': len(kids), 'props': []}
            for pid in PIDS7:
                try:
                    rec['props'].append(cur.GetPropertyValue(pid))
                except Exception:
                    rec['props'].append(None)
            nodes.append(rec)
            for kid in reversed(kids):
                stack.append((kid, depth + 1))
        return True, nodes

    def label_of(self, node):
        props = node.get('props') if isinstance(node, dict) else None
        if props:
            return props[0] or ''
        return getattr(node, 'name', '') or ''


def run(args):
    stack = NewStack() if args.stack == 'new' else OldStack()
    out = {'stack': stack.name, 'window': args.window, 'python': sys.version.split()[0],
           'items': {}, 'error': None}
    items = out['items']

    # S1 冷启动 → root
    t0 = _now()
    root = stack.root()
    items['S1_root_cold_ms'] = [_ms(t0)]

    # S2 桌面 → 按名找顶层窗口（两栈都用各自惯用法）
    reps = []
    win = None
    for _ in range(args.rep):
        t0 = _now()
        win = stack.find_window(args.window)
        reps.append(_ms(t0))
    items['S2_find_window_ms'] = reps
    if win is None:
        out['error'] = 'window not found: %s' % args.window
        return out

    # S3 取直接子级
    items['S3_children_ms'] = []
    for _ in range(args.rep):
        t0 = _now()
        kids = stack.children(win)
        items['S3_children_ms'].append(_ms(t0))
    items['S3_child_count'] = len(kids)

    # S4 整树建树 + 属性
    items['S4_tree_ms'] = []
    nodes = []
    for _ in range(args.tree_rep):
        t0 = _now()
        ok, nodes = stack.tree(win)
        items['S4_tree_ms'].append(_ms(t0))
        items['S4_tree_ok'] = bool(ok)
        items['S4_node_count'] = len(nodes)

    # S5 单属性 live 读（16 项各一次，重复 tree_rep 次取均值）
    per = {}
    for pid, pname in PIDS:
        samples = []
        for _ in range(args.prop_rep):
            t0 = _now()
            try:
                stack.prop(win, pid)
                samples.append(_ms(t0))
            except Exception:
                samples.append(None)
        per[pname] = samples
    items['S5_prop_live_ms'] = per

    # S6 连续 100 次（热）
    t0 = _now()
    for _ in range(100):
        stack.prop(win, 30000)
    items['S6_burst100_ms'] = [_ms(t0)]

    # S7 间隔 100 ms ×10
    spaced = []
    for _ in range(10):
        time.sleep(0.1)
        t0 = _now()
        stack.prop(win, 30000)
        spaced.append(_ms(t0))
    items['S7_spaced10_ms'] = spaced

    # S8 在已建树里按名字找第一个后代
    target = None
    for n in nodes[1:]:
        if stack.label_of(n):
            target = stack.label_of(n)
            break
    reps = []
    for _ in range(args.rep):
        t0 = _now()
        hit = None
        for n in nodes[1:]:
            if stack.label_of(n) == target:
                hit = n
                break
        reps.append(_ms(t0))
    items['S8_find_in_tree_ms'] = reps
    items['S8_target'] = target

    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stack', choices=('new', 'old'), required=True)
    ap.add_argument('--window', default='资源监视器')
    ap.add_argument('--rep', type=int, default=5)
    ap.add_argument('--tree-rep', type=int, default=3)
    ap.add_argument('--prop-rep', type=int, default=3)
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    try:
        out = run(args)
    except Exception as exc:  # 单个栈失败也要有 JSON，便于对账
        import traceback
        out = {'stack': args.stack, 'window': args.window, 'items': {},
               'error': '%s: %s' % (type(exc).__name__, exc),
               'traceback': traceback.format_exc()}
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
        with open(args.out, 'w', encoding='utf-8') as f:
            f.write(text)
        print('written %s (error=%s)' % (args.out, out.get('error')))
    else:
        print(text)


if __name__ == '__main__':
    main()
