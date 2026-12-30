"""1.1.0：事件增量三种变化的可抄样例 —— 真跑，两种结局都打出来。

三种变化对应 UIA 的 ``StructureChangeType`` 与属性事件：

===== ==================== ============================================
变化  事件                 判据
===== ==================== ============================================
新增  ``StructureChanged``  ``data['change']`` 为 0（ChildAdded）/ 4（SubtreeCreated）
消失  ``StructureChanged``  ``data['change']`` 为 1（ChildRemoved）/ 3（ChildrenInvalidated）
改动  ``AutomationPropertyChanged``  ``data['property_id']`` 命中你关心的那项
===== ==================== ============================================

**关键前提（实测，别信理论）**：provider 不保证上报。WinForms 走 MSAA 桥，
实测只稳定上报 ``FocusChanged``，结构与属性事件经常一条都不来；Chromium 系
（浏览器、Electron）结构与属性事件比较齐。所以三条样例都带**兜底重枚举**，
事件没来就退回「重新枚举这一支再 diff」——降级要看得见，不装作事件到了。

用法（先起 ``bench/action_target.ps1``）::

    python bench/event_recipes.py
"""

from __future__ import annotations

import time

from spycore.uiapp import events, quick

TARGET = 'spycore-action-target'
WAIT = 1.5


def child_added(root, *, seconds: float = WAIT):
    """新增节点：订阅结构事件，只认 ChildAdded / SubtreeCreated。

    返回 ``(事件列表, 是否走了兜底)``。兜底 = 事件没来，调用方自己重枚举这一支。
    """
    bus = events.EventBus()
    try:
        sub = bus.listen('StructureChanged', root, scope='subtree')
        try:
            hits = []
            deadline = time.monotonic() + seconds
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                ev = sub.get(timeout=left)
                if ev is None:
                    break
                if ev.data.get('change') in (0, 4):
                    hits.append(ev)
            return hits, not hits
        finally:
            sub.close()
    finally:
        bus.close()


def child_removed(root, *, seconds: float = WAIT):
    """节点消失：同一订阅，只认 ChildRemoved / ChildrenInvalidated。"""
    bus = events.EventBus()
    try:
        sub = bus.listen('StructureChanged', root, scope='subtree')
        try:
            hits = []
            deadline = time.monotonic() + seconds
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                ev = sub.get(timeout=left)
                if ev is None:
                    break
                if ev.data.get('change') in (1, 3):
                    hits.append(ev)
            return hits, not hits
        finally:
            sub.close()
    finally:
        bus.close()


def property_changed(element, property_name: str, *, trigger=None,
                     seconds: float = WAIT):
    """属性变化：只盯一项属性（不给 ``properties`` 会把整棵树的变动都收进来）。"""
    pid = int(__import__('spycore.uiapp.props', fromlist=['PROPERTY_IDS'])
              .PROPERTY_IDS[property_name])
    bus = events.EventBus()
    try:
        sub = bus.listen('AutomationPropertyChanged', element,
                         scope='element', properties=[property_name])
        if trigger is not None:
            trigger()                        # 订阅建好之后再动手，事件才收得到
        try:
            hits = []
            deadline = time.monotonic() + seconds
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                ev = sub.get(timeout=left)
                if ev is None:
                    break
                if ev.data.get('property_id') == pid:
                    hits.append(ev)
            return hits, not hits
        finally:
            sub.close()
    finally:
        bus.close()


def _fallback_cost(element) -> tuple[int, float]:
    """兜底重枚举的代价：这一支现有多少子级、重新问一遍要多久。"""
    started = time.perf_counter()
    kids = element.children()
    return len(kids), (time.perf_counter() - started) * 1000.0


def main() -> int:
    win = quick.window(TARGET)
    if win is None:
        print(f'靶窗 {TARGET} 不在，先跑 bench/action_target.ps1')
        return 2
    static = None
    for el in win.descendants(cached=True):
        if el.control_type == 50020:          # UIA_TextControlTypeId：靶窗里的计数 Static
            static = el
            break
    btn = win.find_first(automation_id='BTN')

    print(f'靶窗 {TARGET}（WinForms/MSAA 桥）—— 事件该来的不该来的都记下来')

    hits, fallback = child_added(win)
    print(f'新增节点：事件 {len(hits)} 条，兜底 {"用了" if fallback else "没用"}')
    hits, fallback = child_removed(win)
    print(f'节点消失：事件 {len(hits)} 条，兜底 {"用了" if fallback else "没用"}')

    if static is not None and btn is not None:
        # 点一下按钮，靶窗里的计数 Static 会改文字 —— 属性事件的最佳触发点。
        # 点击必须在**同一个线程**里做（UIA 元素绑定套间），所以这里不走线程。
        from spycore.uiapp import actions

        def trigger():
            actions.click(btn)

        hits, fallback = property_changed(static, 'name', trigger=trigger, seconds=2.0)
        print(f'属性变化（计数 Static 的 name）：事件 {len(hits)} 条，'
              f'兜底 {"用了" if fallback else "没用"}')
    else:
        print('属性变化：靶窗里没有 Static/BTN，跳过（不影响样例本身）')

    count, cost = _fallback_cost(win)
    print(f'兜底重枚举这一支：{count} 个子级、{cost:.2f} ms —— 这就是「事件空白」的代价')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
