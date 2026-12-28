# -*- coding: utf-8 -*-
r"""spycore 最小示例：只用 spycore，不 import 任何产品代码。

跑法（在仓库根目录）：
    .\.venv\Scripts\python.exe pkg\examples\demo.py
    .\.venv\Scripts\python.exe pkg\examples\demo.py 记事本

做四件事：找一个顶层窗口 → 建它的整棵子树 → 读几个属性 → 导出前几层结构。
默认窗口是「资源监视器」，找不到就取桌面上第一个有标题的窗口。
"""
from __future__ import annotations

import sys
import time

from spycore.uiapp.quick import com_apartment, root_element
from spycore.uiapi.walk import build_tree


def pick_window(root, title: str | None):
    from spycore.uiapp.runtime import SCOPE_CHILDREN
    if title:
        hit = root.find_first(scope=SCOPE_CHILDREN, name=title)
        if hit is not None:
            return hit
        print(f'[warn] 没找到标题为 {title!r} 的顶层窗口，改取第一个有标题的窗口')
    for el in root.children():
        try:
            if el.name:
                return el
        except Exception:                     # 个别窗口读名字会失败，跳过
            continue
    return None


def main(argv):
    title = argv[1] if len(argv) > 1 else '资源监视器'
    with com_apartment():
        root = root_element()

        t0 = time.perf_counter()
        win = pick_window(root, title)
        if win is None:
            print('没有可用的顶层窗口，退出')
            return 1
        print('窗口        : %s' % win.summary())
        print('找窗口耗时  : %.1f ms' % ((time.perf_counter() - t0) * 1000))

        t0 = time.perf_counter()
        node, truncated = build_tree(win, cached=True)
        cost = (time.perf_counter() - t0) * 1000
        nodes = list(node.iter_descendants())
        print('建树耗时    : %.1f ms（%d 个节点，truncated=%s）'
              % (cost, len(nodes) + 1, truncated))
        if nodes:
            print('平均每节点  : %.2f ms' % (cost / (len(nodes) + 1)))

        print('\n前 10 个节点：')
        print('  深度  类型                 AutomationId                 名称')
        for n in ([node] + nodes)[:10]:
            print('  %-4s  %-18s  %-28s  %s'
                  % (n.depth, (n.type_name or '')[:18],
                     (n.automation_id or '')[:28], (n.name or '')[:40]))

        # 直接子级：控件视图 / raw 视图各数一次
        kids = win.children()
        raw_kids = win.raw_children()
        print('\n直接子级    : 控件视图 %d 个 / raw 视图 %d 个' % (len(kids), len(raw_kids)))

        if kids:
            first = kids[0]
            print('首个子的属性: name=%r type=%r rect=%s enabled=%s'
                  % (first.name, first.control_type_name, first.rect, first.is_enabled))
    print('OK')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))

