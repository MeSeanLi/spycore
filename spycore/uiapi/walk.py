"""纯数据的树结构与遍历。

跨线程只传 ``Node``：它是普通 dataclass，不持有任何 COM 引用，UI 线程随便读。
UIA 的树是按「取一次子节点」逐层展开的——没有一次拿全树的 API，
所以展开策略就是本层的性能核心：能用缓存取子节点就用，能不往下钻就不钻。
"""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass, field

from spycore.uiapp.errors import UiaCancelled, UiaError, UiaStale
from spycore.uiapp.element import Element
from spycore.uiapp.metrics import Metrics

#: 每处理多少个节点回调一次进度。太大界面像卡住，太小自己成了瓶颈。
PROGRESS_STRIDE = 128


@dataclass
class Node:
    """一个控件节点的快照。无 COM 引用，可跨线程、可序列化。"""

    control_type: int = 0
    type_name: str = ''
    name: str = ''
    class_name: str = ''
    automation_id: str = ''
    rect: tuple[int, int, int, int] | None = None
    runtime_id: tuple[int, ...] = ()
    process_id: int = 0
    framework_id: str = ''
    is_enabled: bool = True
    is_offscreen: bool = False
    depth: int = 0
    stale: bool = False          # 读到一半元素失效：这条分支只留占位，不展开
    error: str = ''              # 列子级失败的原因（非失效类）；空串表示正常
    children: list['Node'] = field(default_factory=list)

    # ---------------------------------------------------------------- 便利

    @property
    def label(self) -> str:
        """界面上显示的名字：Name > AutomationId > ClassName。"""
        return self.name or self.automation_id or self.class_name

    @property
    def size(self) -> tuple[int, int]:
        if not self.rect:
            return (0, 0)
        left, top, right, bottom = self.rect
        return (max(0, right - left), max(0, bottom - top))

    def iter_descendants(self):
        """深度优先遍历所有后代（不含自己）。"""
        stack = list(reversed(self.children))
        while stack:
            node = stack.pop()
            yield node
            stack.extend(reversed(node.children))

    def __len__(self) -> int:
        return len(self.children)


def node_from(element: Element, depth: int, metrics: Metrics | None = None,
              extra: bool = False) -> Node:
    """从一个（通常已缓存的）Element 取快照。属性读取顺序按缓存局部性排。

    元素在读取途中失效时返回 ``stale=True`` 的占位节点，而不是让整棵树崩掉：
    资源监视器这类每秒重建控件的 provider，一次四层遍历里必然掉几个节点，
    这时正确的语义是「这一个没了」，不是「这次侦察失败」。

    ``extra``：``process_id`` / ``framework_id`` / ``is_enabled`` 这三项**不在**
    子树缓存清单里，读一次就是一次跨进程往返。全仓库没有任何消费方用
    ``Node`` 上的这三个字段（``ProcessGuard`` 用的是根元素的 pid，只取一次），
    而它们在资源监视器上单节点最贵 —— 三项合计约 +1.5 s / 5400 节点。
    所以默认不取；确实需要这三个字段的调用方显式传 ``extra=True``。
    """
    with (metrics.span('read') if metrics is not None else nullcontext()):
        try:
            node = Node(
                control_type=element.control_type,
                type_name=element.control_type_name,
                name=element.name,
                class_name=element.class_name,
                automation_id=element.automation_id,
                rect=element.rect,
                runtime_id=element.runtime_id,
                is_offscreen=element.is_offscreen,
                depth=depth,
            )
            if extra:
                node.process_id = element.process_id
                node.framework_id = element.framework_id
                node.is_enabled = element.is_enabled
        except UiaStale:
            if metrics is not None:
                metrics.add('stale')
            return Node(depth=depth, stale=True)
    if metrics is not None:
        metrics.add('nodes')
    return node


def _enumerate(element: Element, cached: bool, metrics: Metrics | None):
    """列子级。返回 ``(children, reason)``：成功时 reason 为 None。

    provider 抽风（资源监视器会回 ``E_FAIL``）重试一次再判定失败，
    但**只废掉这一支**，不让整棵树倒下——侦察工具的职责是「尽量多拿到」，
    一个分支拿不到要标在节点上，而不是丢掉整次结果。
    """
    for attempt in (1, 2):
        try:
            with (metrics.span('enumerate') if metrics is not None else nullcontext()):
                return element.children(cached=cached), None
        except UiaStale:
            return None, 'stale'                  # 元素没了，重试没有意义
        except UiaError as exc:
            if attempt == 2:
                return None, str(exc)
    return None, 'unknown'


def build_tree(
    root: Element,
    *,
    max_depth: int = 0,
    max_nodes: int = 0,
    should_descend=None,
    on_progress=None,
    should_cancel=None,
    cached: bool = True,
    on_node=None,
    metrics: Metrics | None = None,
) -> tuple[Node, bool]:
    """展开 ``root`` 的子树。

    参数
    ----
    max_depth : 0 表示不限。1 表示只取直接子元素。
    max_nodes : 0 表示不限。超限即停，返回的 ``truncated`` 为 True。
    should_descend(node) : 返回 False 的节点只留快照、不展开。用于跳过
        离屏分支、超大容器（比如浏览器整页 DOM）。
    on_progress(done) : 每 ``PROGRESS_STRIDE`` 个节点回调一次。
    should_cancel() : 返回 True 时抛 ``UiaCancelled``。
    cached : True 走缓存批量取值（默认，快）；False 逐属性实时读取（慢，仅用于对账）。
    on_node(node) : 每产出一个节点回调一次。用于探活、落盘、增量绘制。
    metrics : 传入时分别累计 ``enumerate``（找元素）与 ``read``（取值）耗时。

    返回
    ----
    ``(root_node, truncated)``
    """
    top = node_from(root, 0, metrics)
    total = 1
    truncated = False
    if on_node is not None:
        on_node(top)
    if top.stale:
        return top, False                  # 根自己就失效了，没得展开
    seeded: list[Element] | None = None
    if cached:
        # 一次调用拿到根的直接子级，且每个子级自带整棵子树的缓存；之后所有
        # 层级的 children() 都走 GetCachedChildren 本地展开。逐层问 provider
        # 是一层一次跨进程往返，几千个节点就是几千次 —— 那才是真源。
        with (metrics.span('enumerate') if metrics is not None else nullcontext()):
            seeded = root.prime_subtree()
    stack: list[tuple[Element, Node, int]] = [(root, top, 0)]

    while stack:
        element, node, depth = stack.pop()

        if max_depth and depth + 1 > max_depth:
            continue

        if seeded is not None:
            children, reason = seeded, None
            seeded = None
        else:
            children, reason = _enumerate(element, cached, metrics)
        if reason is not None:
            node.stale = reason == 'stale'
            node.error = '' if node.stale else reason
            if metrics is not None:
                metrics.add('stale' if node.stale else 'failed')
            continue
        level: list[tuple[Element, Node, int]] = []
        for child_el in children:
            if max_nodes and total >= max_nodes:
                truncated = True
                break
            child = node_from(child_el, depth + 1, metrics)
            node.children.append(child)
            total += 1
            if on_node is not None:
                on_node(child)
            if child.stale:
                continue                       # 元素已失效，展开它只会连环报错
            if should_descend is None or should_descend(child):
                level.append((child_el, child, depth + 1))

        # 反序压栈，弹出时就是原始兄弟顺序
        stack.extend(reversed(level))

        if truncated:
            break
        if on_progress is not None and total % PROGRESS_STRIDE < len(children):
            on_progress(total)
        if should_cancel is not None and should_cancel():
            raise UiaCancelled('用户取消', op='build_tree')

    return top, truncated
