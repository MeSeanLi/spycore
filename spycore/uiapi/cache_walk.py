"""缓存子树的本地遍历（零 RPC）：NewUIA 与 gcs 共用的一份。

这段「先序展开 + 每层带身份」的遍历，坑是同一批：
``GetCachedChildren()`` 返回空列表 = **确定叶子**，返回 ``None``／抛错 = **未知**，
两者绝不能混（把未知当叶子会永久剪枝，用户点不开那一支）；身份要按元素自身
rid 记，不能靠遍历顺序把 A 的身份贴给 B；展开顺序保持 raw 先序，界面行号才
和现场一致。

目前的调用点只有 gcs 的 ``_SubtreeIndex._walk_cached_root``。
``LazyTree.from_cache_snapshot`` 的建表栈**仍是自己的实现**：它还同时承担单层
封顶、节点/深度截断、残缺自检整树回滚、``loaded`` 三态与 ``foundIndex`` 计数，
本函数的签名表达不了这些（要接就得先扩 API 或加 on_node/should_stop 回调）。
别把「遍历已单源」当成既定事实。

这里只提供**纯遍历**：身份怎么读、子级怎么算由调用方注入，策略留在各自模块。
每个子元素的身份**只读一次**，随父级一起交出去，调用方不必再为同一元素重复读属性。
"""

from __future__ import annotations

#: 公开面（0.3.1 起显式声明；改/删要走 README 的弃用流程）。
__all__ = [
    'walk_cached',
]

def _pack(kids, identity, children):
    """把直接子级连同各自身份打包；子级未知的项保留但不再展开。"""
    out = []
    for child in kids:
        c_info, c_ct = identity(child)
        out.append((child, c_info, c_ct, children(child)))
    return out

def walk_cached(root, identity, children):
    """先序遍历一棵已缓存的子树。

    ``identity(el)`` 返回 ``(身份, ct_num)``；``children(el)`` 返回该元素的
    直接子级列表，``None`` 表示子级未知。

    产出 ``(元素, 身份, ct_num, 子项列表)``，子项为
    ``(子元素, 子身份, 子ct, 子子级)`` 且**身份已经读好**；``子子级`` 为
    ``None`` 表示「未知」，调用方不能当空集。

    根的子级未知时一次都不产出：调用方据此判定「这份缓存不可信」。
    """
    info, ct = identity(root)
    kids = children(root)
    if kids is None:
        return
    stack = [(root, info, ct, _pack(kids, identity, children))]
    while stack:
        el, inf, ctn, packed = stack.pop()
        yield el, inf, ctn, packed
        stack.extend(reversed([item for item in packed if item[3] is not None]))
