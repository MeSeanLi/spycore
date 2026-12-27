"""进程哨兵：边遍历边看目标还在不在。

为什么必须有这个：UIA 的 provider 是**跑在目标进程里**的代码。我们发一次
FindAll，等于在对方进程里执行一段它的代码；那段代码里任何一个未处理异常、
栈溢出或断言失败，死的都是**目标进程**，我们这边只会看到「调用超时」或
「元素不可用」，而且往往要等几十秒。

EMC（Simphony，.NET/WinForms）就是典型：一深挖到网格行，读一半自己就退了，
日志里连崩溃记录都没有。有了哨兵，至少能在崩溃发生的那个节点上停住，
把「展开到第几个、到哪一层、叫什么名字」记下来，下次就知道该绕开哪里。
"""

from __future__ import annotations

#: 公开面（0.3.1 起显式声明；改/删要走 README 的弃用流程）。
__all__ = [
    'ProcessGuard',
]

import psutil

from spycore.uiapp.errors import UiaTargetGone
from .walk import Node

class ProcessGuard:
    """每 N 个节点检查一次目标进程是否还活着。"""

    __slots__ = ('pid', 'every', 'count', 'last', '_is_alive')

    def __init__(self, pid: int, *, every: int = 50, is_alive=None) -> None:
        self.pid = int(pid)
        self.every = max(1, int(every))
        self.count = 0
        self.last: Node | None = None
        self._is_alive = is_alive or psutil.pid_exists

    def check(self, node: Node) -> None:
        """遍历回调。到点就探活，死了就带着最后一站信息抛出。"""
        self.count += 1
        self.last = node
        if self.count % self.every:
            return
        if self._is_alive(self.pid):
            return
        raise UiaTargetGone(
            f'目标进程 pid={self.pid} 在展开到第 {self.count} 个节点时消失'
            f'（最后一站 depth={node.depth} {node.type_name} {node.label[:40]!r} '
            f'class={node.class_name[:30]!r}）',
            op='crash_watch',
        )
