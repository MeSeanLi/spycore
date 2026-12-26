# -*- coding: utf-8 -*-
r"""0.2.7 缓存语义的真机检查：**只缓存 Pattern 对象，绝不缓存状态值**。

为什么必须有这份脚本：`Element.pattern()` 自 0.2.7 起按元素缓存
``(PatternId, typed, interface) -> Pattern``，一旦有人"顺手"把读到的
``CurrentExpandCollapseState`` / ``CurrentValue`` 也塞进缓存，所有「盯着一个控件
看变化」的用法就静默失效了 —— 这种错误不会抛异常，只会给出旧值。

跑法（需要真桌面：会开一次记事本、改一次文本，最后关掉）：

    cd D:\ControlCatcher
    $env:PYTHONPATH='D:\ControlCatcher'; $env:PYTHONUTF8='1'
    .\.venv\Scripts\python.exe bench\live_cache_check.py

期望：每行 PASS，末行 `ALL PASS`。
"""
from __future__ import annotations

import subprocess
import sys
import time

from spycore.uiapp import quick
from spycore.uiapp.runtime import SCOPE_CHILDREN, SCOPE_DESCENDANTS

EXPAND = 10005
TOGGLE = 10015
VALUE = 10002
WINDOW = '资源监视器'

fails: list[str] = []


def check(label: str, ok: bool, detail: str = '') -> None:
    print(('PASS  ' if ok else 'FAIL  ') + label + (f'   {detail}' if detail else ''))
    if not ok:
        fails.append(label)


def find_expandable(win):
    """找一个**真的能展开收起**的控件。

    ExpandCollapseState=3 是 LeafNode —— 有 Pattern 但不可展开，对它 Collapse()
    会抛 COMError(-2147220991)。只接受 0/1/2（收起/展开/半展开）。
    """
    for el in win.find_all(scope=SCOPE_DESCENDANTS, cached=False):
        if not el.name:
            continue
        pat = el.pattern(EXPAND)
        if pat is None:
            continue
        try:
            if pat.CurrentExpandCollapseState in (0, 1, 2):
                return el
        except Exception:                     # noqa: BLE001  读状态失败的跳过
            continue
    return None


def main() -> int:
    notepad = subprocess.Popen(['notepad.exe'])
    time.sleep(1.6)
    try:
        with quick.com_apartment():
            quick.warmup()
            root = quick.root_element()
            check('root_element() 复用同一个对象', root is quick.root_element())

            win = root.find_first(scope=SCOPE_CHILDREN, name=WINDOW)
            if win is None:
                print(f'跳过 UI 部分：找不到「{WINDOW}」窗口')
                return 1

            # --- 状态读必须是活值 -------------------------------------------------
            target = find_expandable(win)
            if target is None:
                check('找到一个可展开的控件', False)
            else:
                pat = target.pattern(EXPAND)
                before = pat.CurrentExpandCollapseState
                pat.Collapse() if before != 0 else pat.Expand()
                time.sleep(0.8)
                mid = target.pattern(EXPAND).CurrentExpandCollapseState
                check('展开状态变化后读到新值（同一 Element）', mid != before,
                      f'{before} -> {mid}')
                if before == 0:                    # 还原到读到的原状态
                    pat.Collapse()
                else:
                    pat.Expand()
                time.sleep(0.8)
                check('状态能还原', target.pattern(EXPAND).CurrentExpandCollapseState == before,
                      f'want {before}, got {target.pattern(EXPAND).CurrentExpandCollapseState}')

            # --- 文本读必须是活值 -------------------------------------------------
            nwin = root.find_first(scope=SCOPE_CHILDREN, class_name='Notepad')
            if nwin is None:
                check('找到记事本窗口', False)
            else:
                edit = nwin.find_first(scope=SCOPE_DESCENDANTS, class_name='Edit')
                t1 = edit.text()
                vp = edit.pattern(VALUE)
                vp.SetValue('LIVE-CHECK')
                time.sleep(0.4)
                t2 = edit.text()
                check('SetValue 之后 text() 读到新值', t2 == 'LIVE-CHECK', f'{t1!r} -> {t2!r}')
                edit.clear_patterns()
                check('clear_patterns() 之后仍能读（重新跨进程取 Pattern）',
                      edit.text() == 'LIVE-CHECK')

            # --- 「不支持也缓存」不能变成永远不支持 ---------------------------------
            edit2 = nwin.find_first(scope=SCOPE_DESCENDANTS, class_name='Edit') if nwin else None
            if edit2 is not None:
                absent = [pid for pid in (10010, 10011, 10012) if edit2.pattern(pid) is None]
                again = [pid for pid in absent if edit2.pattern(pid) is None]
                check('不支持的 Pattern 连续两次都给 None（不抛）', absent == again, f'pids={absent}')
                edit2.clear_patterns()
                check('clear_patterns() 后结论不变（仍是 None）',
                      all(edit2.pattern(pid) is None for pid in absent))
    finally:
        subprocess.run(['taskkill', '/F', '/PID', str(notepad.pid)], capture_output=True)

    # --- 嵌套套间不能把根缓存打断（第三方复核 2026-12-26 的建议-1） ------------
    with quick.com_apartment():
        r1 = quick.root_element()
        quick.find_top_window('资源监视器')          # 内部再套一层 com_apartment
        r2 = quick.root_element()
        check('嵌套套间内 find_top_window 之后根仍是同一对象', r1 is r2)
        quick.root_children()                        # 同样会再套一层
        check('嵌套套间内 root_children 之后根仍是同一对象', r1 is quick.root_element())

    print('ALL PASS' if not fails else f'FAILED {len(fails)}: {fails}')
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
