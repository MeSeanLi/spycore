"""整树快照：一次遍历拿到纯数据树（不持任何 COM 指针）。

跑法::

    python examples/04_walk_tree.py [窗口标题] [最大深度]

这是「扫一遍控件树」的正确写法：`uiapi.build_tree` 边走边把节点压成 `Node`，
你可以在**任何线程**上事后处理这棵树，不用再回 COM。资源监视器这种几千节点的
窗口，用 `max_depth` / `max_nodes` 控制规模。
"""
import sys

from spycore.uiapi import build_tree
from spycore.uiapp import quick

title = sys.argv[1] if len(sys.argv) > 1 else ''
depth = int(sys.argv[2]) if len(sys.argv) > 2 else 3
if not title:
    for item in quick.top_level():
        if item['name']:
            title = item['name']
            break

def walk(node):
    yield node
    for child in node.children:
        yield from walk(child)

with quick.com_apartment():
    element = quick.window(title)
    if element is None:
        raise SystemExit(f'找不到窗口 {title!r}')
    tree, truncated = build_tree(element, max_depth=depth, max_nodes=2000)

nodes = list(walk(tree))
stale = sum(1 for n in nodes if n.stale)
print(f'窗口 {title!r}：{len(nodes)} 个节点，深度上限 {depth}，'
      f'失效占位 {stale}，{"被 max_nodes 截断" if truncated else "完整"}')
for node in nodes[:8]:
    indent = '  ' * node.depth
    print(f'{indent}{node.type_name:<18} {node.label[:32]}')

print('OK —— 这棵树是纯数据，可以在别的线程上继续处理')
