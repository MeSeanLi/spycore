# -*- coding: utf-8 -*-
r"""按 API 逐个对表的 A/B：spycore(NewUIA) vs uiautomation 2.0.29。

和 bench_ab.py 的区别：那份测「整条用法链」，这份测**单个常用调用**的稳态耗时，
用来回答「常用功能我们到底比老包快还是慢」，并据此逐项优化。

口径要点（血泪教训）：
  * 老包的 `Control(...)` 是**惰性**的：构造不搜索，必须 `Exists(0, 0)` 才算真干过活；
    不强制就会量出 0.002 ms 这种假数。
  * 老包的 `WalkControl` 在本机返回 0 个节点（空实现），整树对比改用
    「递归 GetChildren + 读 Name」这条老包真正的用法。
  * 两栈各自独立进程、交错多轮取中位数，同目标、同迭代次数。

跑法：
  cd D:\ControlCatcher
  $env:PYTHONPATH='D:\ControlCatcher'; $env:PYTHONUTF8='1'
  D:\ControlCatcher\.venv\Scripts\python.exe bench\api_ab.py --stack new --out D:\DoubaoOut\api_new.json
  D:\DoubaoOut\venv-orig\Scripts\python.exe bench\api_ab.py --stack old --out D:\DoubaoOut\api_old.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time

WINDOW = '资源监视器'
CHILD_NAME = 'RPM_Window'     # 窗口直接子级（两栈都存在）
DEEP_NAME = '网络'            # 需要往下的名字


def now() -> float:
    return time.perf_counter()


# ---------------------------------------------------------------- 新栈
def build_new():
    from spycore.uiapp import quick
    from spycore.uiapp.runtime import SCOPE_CHILDREN, SCOPE_DESCENDANTS

    quick.com_apartment().__enter__()
    quick.warmup()
    root = quick.root_element()
    win = root.find_first(scope=SCOPE_CHILDREN, name=WINDOW)
    if win is None:
        raise SystemExit('新版：找不到资源监视器窗口')
    rect = win.rect or (0, 0, 200, 200)
    point = ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)
    same_pair = [win, root.find_first(scope=SCOPE_CHILDREN, name=WINDOW)]

    def tree_count():
        from spycore.uiapi.walk import build_tree
        counter = [0]

        def _count(_node):
            counter[0] += 1

        build_tree(win, on_node=_count)
        return counter[0]

    # Pattern 派生状态读：目标只扫一次，后面每轮都是「同一控件反复读状态」，
    # 这正是老用法（GetXxxPattern() 每次重新跨进程取）最吃亏的地方。
    tcache = {}

    def targets():
        if 'v' in tcache:
            return tcache['v']
        found = {}
        for el in win.find_all(scope=SCOPE_DESCENDANTS):
            kind = el.legacy_type_name
            if 'expand' not in found and el.name == 'CPU' and kind == 'GroupControl':
                try:
                    if el.pattern(10005) is not None:
                        found['expand'] = el
                        continue
                except Exception:
                    pass
            if 'scroll' not in found and el.name == 'CPU' and kind == 'ListControl':
                try:
                    if el.pattern(10004) is not None:
                        found['scroll'] = el
                        continue
                except Exception:
                    pass
            if 'toggle' not in found and el.name == 'ShellExperienceHost.exe' and kind == 'ListItemControl':
                try:
                    if el.pattern(10015) is not None:
                        found['toggle'] = el
                        continue
                except Exception:
                    pass
            if len(found) == 3:
                break
        tcache['v'] = found
        return found

    return {
        'pat_expand': lambda: targets()['expand'].pattern(10005).CurrentExpandCollapseState,
        'pat_scroll': lambda: targets()['scroll'].pattern(10004).CurrentVerticalScrollPercent,
        'pat_toggle': lambda: targets()['toggle'].pattern(10015).CurrentToggleState,
        'root': lambda: quick.root_element(),
        'find_top': lambda: root.find_first(scope=SCOPE_CHILDREN, name=WINDOW),
        'top_names': lambda: [c.name for c in root.find_all(scope=SCOPE_CHILDREN)][:12],
        'children': lambda: win.children(),
        'children_names': lambda: [c.name for c in win.children()],
        'prop_name': lambda: win.name,
        'prop_rect': lambda: win.rect,
        'prop_ct': lambda: win.control_type,
        'props16': lambda: (
            win.name, win.rect, win.automation_id, win.class_name, win.control_type,
            win.control_type_name, win.process_id, win.native_window_handle,
            win.help_text, win.accelerator_key, win.access_key, win.is_enabled,
            win.is_offscreen, win.is_keyboard_focusable, win.has_focus, win.runtime_id),
        'find_child': lambda: win.find_first(scope=SCOPE_CHILDREN, name=CHILD_NAME),
        'find_desc': lambda: win.find_first(scope=SCOPE_DESCENDANTS, name=DEEP_NAME),
        'from_point': lambda: quick.element_from_point(*point),
        'focused': lambda: quick.focused_element(),
        'clickable': lambda: win.clickable_point(),
        'same': lambda: same_pair[0].same(same_pair[1]),
        'pattern': lambda: win.pattern(10009),
        'text': None,
        'tree': tree_count,
        'tree_label': 'build_tree(on_node)',
    }, root, win


# ---------------------------------------------------------------- 老栈
def build_old():
    import uiautomation as auto

    auto.SetGlobalSearchTimeout(10)
    root = auto.GetRootControl()
    win = auto.WindowControl(searchDepth=1, Name=WINDOW)
    if not win.Exists(0, 0):
        raise SystemExit('老包：找不到资源监视器窗口')
    rect = win.BoundingRectangle
    point = ((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
    same_pair = [win, auto.WindowControl(searchDepth=1, Name=WINDOW)]

    def find_top():
        c = auto.WindowControl(searchDepth=1, Name=WINDOW)
        c.Exists(0, 0)
        return c

    def find_child():
        c = win.Control(searchDepth=1, Name=CHILD_NAME)
        c.Exists(0, 0)
        return c

    def find_desc():
        c = win.Control(Name=DEEP_NAME)
        c.Exists(0, 0)
        return c

    def tree_count():
        count = [0]

        def walk(control):
            try:
                kids = control.GetChildren()
            except Exception:            # resmon 深层节点 provider 会 E_FAIL
                return
            for kid in kids:
                count[0] += 1
                try:
                    kid.Name                 # 和老用法一样：每个节点读一次属性
                except Exception:
                    pass
                walk(kid)

        walk(win)
        return count[0]

    tcache = {}

    def targets():
        if 'v' in tcache:
            return tcache['v']
        found = {}
        queue = [win]
        while queue and len(found) < 3:
            node = queue.pop(0)
            try:
                kids = list(node.GetChildren())
            except Exception:
                continue
            for kid in kids:
                try:
                    nm = kid.Name
                except Exception:
                    nm = ''
                try:
                    kind = kid.ControlTypeName
                except Exception:
                    kind = ''
                if 'expand' not in found and nm == 'CPU' and kind == 'GroupControl':
                    try:
                        if kid.GetExpandCollapsePattern() is not None:
                            found['expand'] = kid
                    except Exception:
                        pass
                elif 'scroll' not in found and nm == 'CPU' and kind == 'ListControl':
                    try:
                        if kid.GetScrollPattern() is not None:
                            found['scroll'] = kid
                    except Exception:
                        pass
                elif 'toggle' not in found and nm == 'ShellExperienceHost.exe' and kind == 'ListItemControl':
                    try:
                        if kid.GetTogglePattern() is not None:
                            found['toggle'] = kid
                    except Exception:
                        pass
                queue.append(kid)
        tcache['v'] = found
        return found

    return {
        'pat_expand': lambda: targets()['expand'].GetExpandCollapsePattern().ExpandCollapseState,
        'pat_scroll': lambda: targets()['scroll'].GetScrollPattern().VerticalScrollPercent,
        'pat_toggle': lambda: targets()['toggle'].GetTogglePattern().ToggleState,
        'root': lambda: auto.GetRootControl(),
        'find_top': find_top,
        'top_names': lambda: [c.Name for c in auto.GetRootControl().GetChildren()][:12],
        'children': lambda: win.GetChildren(),
        'children_names': lambda: [c.Name for c in win.GetChildren()],
        'prop_name': lambda: win.Name,
        'prop_rect': lambda: win.BoundingRectangle,
        'prop_ct': lambda: win.ControlType,
        'props16': lambda: (
            win.Name, win.BoundingRectangle, win.AutomationId, win.ClassName, win.ControlType,
            win.LocalizedControlType, win.ProcessId, win.NativeWindowHandle,
            win.HelpText, win.AcceleratorKey, win.AccessKey, win.IsEnabled,
            win.IsOffscreen, win.IsKeyboardFocusable, win.HasKeyboardFocus, win.GetRuntimeId()),
        'find_child': find_child,
        'find_desc': find_desc,
        'from_point': lambda: auto.ControlFromPoint(*point),
        'focused': lambda: auto.GetFocusedControl(),
        'clickable': lambda: win.GetClickablePoint(),
        'same': lambda: auto.ControlsAreSame(same_pair[0], same_pair[1]),
        'pattern': lambda: win.GetPattern(auto.PatternId.WindowPattern),
        'text': None,
        'tree': tree_count,
        'tree_label': '递归 GetChildren + 读 Name',
    }, root, win


SCENARIOS = [
    ('root', '取桌面 root', 50),
    ('find_top', '桌面里按名找顶层窗口', 20),
    ('top_names', '桌面子级名册（读 12 个 name）', 10),
    ('children', '取窗口直接子级', 60),
    ('children_names', '子级 + 读全部 name', 40),
    ('prop_name', '单属性 name 实时读', 300),
    ('prop_rect', '单属性 rect 实时读', 300),
    ('prop_ct', '单属性 control_type 实时读', 300),
    ('props16', '16 个属性各读一次', 20),
    ('find_child', '子级里按 name 找一个', 100),
    ('find_desc', '后代里按 name 找一个', 20),
    ('from_point', '屏幕坐标反查元素', 60),
    ('focused', '取焦点元素', 60),
    ('clickable', '取可点击点', 60),
    ('same', '判两个元素是否同一个', 100),
    ('pattern', '取 WindowPattern', 200),
    ('pat_expand', '读展开状态（ExpandCollapse）', 200),
    ('pat_scroll', '读滚动位置（Scroll）', 200),
    ('pat_toggle', '读勾选状态（Toggle）', 200),
    ('text', '读编辑框文本（记事本 Edit）', 200),
    ('tree', '整树（含逐节点读属性）', 3),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--stack', choices=('new', 'old'), required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--rounds', type=int, default=1)
    ap.add_argument('--only', default='',
                    help='只跑这些场景（逗号分隔的 key，如 props16,prop_name）；'
                         '定位单个 API 的差距用它，别每次把整树也跑一遍')
    args = ap.parse_args()
    only = {k.strip() for k in args.only.split(',') if k.strip()}

    api, root, win = (build_new() if args.stack == 'new' else build_old())

    notepad = subprocess.Popen(['notepad.exe'])
    time.sleep(1.8)
    edit = None
    try:
        if args.stack == 'new':
            from spycore.uiapp.runtime import SCOPE_CHILDREN, SCOPE_DESCENDANTS
            nwin = root.find_first(scope=SCOPE_CHILDREN, class_name='Notepad')
            if nwin is not None:
                edit = nwin.find_first(scope=SCOPE_DESCENDANTS, class_name='Edit')
                if edit is not None:
                    api['text'] = (lambda el=edit: el.text())
        else:
            import uiautomation as auto
            nwin = auto.WindowControl(searchDepth=1, ClassName='Notepad')
            if nwin.Exists(0, 0):
                cand = nwin.EditControl(searchDepth=4)
                if cand.Exists(0, 0):
                    edit = cand
                    api['text'] = (lambda el=edit: el.GetValuePattern().Value)

        out = {'stack': args.stack, 'window': WINDOW, 'scenario': {}}
        for key, label, iters in SCENARIOS:
            if only and key not in only:
                continue
            fn = api.get(key)
            if fn is None or (key == 'text' and edit is None):
                out['scenario'][key] = {'label': label, 'skip': '目标控件不存在'}
                print(f'{key:16s} skip')
                continue
            try:
                for _ in range(3):
                    fn()
            except Exception as exc:  # noqa: BLE001
                out['scenario'][key] = {'label': label, 'skip': f'{type(exc).__name__}: {exc}'}
                print(f'{key:16s} skip（{type(exc).__name__}）')
                continue
            rounds, nodes = [], None
            for _ in range(max(1, args.rounds)):
                t0 = now()
                for _ in range(iters):
                    sink = fn()
                rounds.append((now() - t0) / iters * 1000)
            if key == 'tree':
                nodes = sink
            med = sorted(rounds)[len(rounds) // 2]
            out['scenario'][key] = {'label': label, 'iters': iters, 'ms_per_op': round(med, 4),
                                    'rounds': [round(r, 4) for r in rounds], 'nodes': nodes}
            print(f'{key:16s} {med:9.4f} ms/次  ×{iters}' + (f'  nodes={nodes}' if nodes else ''))
        with open(args.out, 'w', encoding='utf-8') as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
        print('JSON ->', args.out)
    finally:
        subprocess.run(['taskkill', '/F', '/PID', str(notepad.pid)], capture_output=True)


if __name__ == '__main__':
    main()
