"""最小原子控件策略 —— 单一事实来源。

这一类问题不是「任务管理器的名称列」一个点：任何自绘/虚拟化框架的
UIA 提供程序都可能对 ``ElementProviderFromPoint`` 只交容器（行、面板、
整块 CoreInput），而真原子明明在树里；反过来 WebView2 这类宿主又会
在 ``DocumentControl`` 处断开命中链。所以「点 → 控件」的解析只允许
有**一份**策略。总纲一条：

    **看得见的优先。** 鼠标落在哪，就选那个位置上看得见的最小控件：
    下钻只走「包含该点」的子级，逐层取最深；候选中被证明是**镜像
    副本**（与确定可见的候选同型同 aid/名字、且链上确定隐藏 —— 任务
    管理器 ``clipped`` 层实锤）的整支出局；**分不出真假时绝不误杀**
    （可见性未知、没有配对、或 WebView2 这类全员谎报 ``IsOffscreen``
    的宿主一律按几何口径交最优，终点守门会在「整支确定隐藏」时上爬
    找可见现场重选）。树里点选、树显示打标走 :mod:`spycore.verdict`
    的裁决索引 —— 同一句总纲的另两个落点，判据原语（配对键、三态
    合并）由裁决模块统一提供，本模块只做流式下钻。

支撑这条总纲的还有两块几何护栏：容器型才往下钻（Button/Edit 等
原子交互控件到手即停，免得把按钮拾成它自己的文字标签）；纯展示
标签唯一盖满容器时算一个视觉单元不拆。配对键走判据降级链：aid
非空用 ``(type, aid)``，aid 空用 ``(type, name)``，两者都空不配对
（空 aid 在 UIA 里是多数，放行会退化成「同型即镜像」，把真目标挤
给装饰元素）。预算与层数封顶，超限交当前最优，绝不为细化卡住悬停。

两个适配端各写一层薄壳，策略本体在这里：

- :func:`spycore.live_access.refine_to_atomic` —— 活元素侧（UIA
  ``Control``），悬停探测、种子重建、刷新重认共用；
- :meth:`gcs.lazy_tree.LazyTree.drill_point` —— 树侧（节点 id），
  命中测试整体失效的宿主（只交 ``CoreInput``）靠几何从根往下走。

两端的判据、打分、上限全部来自本模块；一致性由
``tests/test_atomic_policy.py`` 钉死（同一棵桩树，两端必须选出同一个
原子）。改动策略只改这里。
"""
from __future__ import annotations

from spycore.verdict import (area, has_area, merge_off, pair_key)

Rect = tuple[int, int, int, int]

__all__ = ['CONTAINER_TYPES', 'LABEL_TYPES', 'BUDGET', 'MAX_LEVELS',
           'has_area', 'contains_point', 'area', 'atomic_descend',
           'pair_key', 'ensure_visible']

#: 「容器型」命中才允许往下细化：Button/Edit 等原子交互控件上的
#: 文字/图形子元素不是独立交互单元，往下走会把按钮拾成它自己的标签。
#: DocumentControl（WebView2/Chromium 的内容根）是纯容器：命中链穿过
#: 它才到真叶子；StatusBar/ToolBar/MenuBar 同理是聚合容器。
CONTAINER_TYPES = frozenset({
    'PaneControl', 'GroupControl', 'TreeItemControl', 'DataItemControl',
    'ListItemControl', 'CustomControl', 'TableControl', 'DataGridControl',
    'ListControl', 'TreeControl', 'HeaderControl', 'HeaderItemControl',
    'WindowControl', 'DocumentControl', 'StatusBarControl',
    'ToolBarControl', 'MenuBarControl',
})
#: 纯展示子级：唯一且盖满容器时，容器+标签算一个视觉单元，不拆。
LABEL_TYPES = frozenset({'TextControl', 'ImageControl'})

#: 病态嵌套的封顶：预算是节点访问次数（每节点计一次），层数是单次
#: 下钻的深度。悬停探测在后台 STA 线程高频跑，超限交当前最优结果，
#: 绝不为细化卡住节奏。
BUDGET = 400
MAX_LEVELS = 24


def contains_point(rect, x, y):
    """标准四边包含：``left <= x < right`` 且 ``top <= y < bottom``。

    「矩形延伸过点」不算包含 —— 8px 宽的窄干扰格就是靠这个判定才不会
    在面积排序里抢走真正的命中格。
    """
    return bool(rect) and rect[0] <= x < rect[2] and rect[1] <= y < rect[3]


def atomic_descend(start, x, y, children_of, rect_of, name_of, type_of,
                   budget=BUDGET, max_levels=MAX_LEVELS,
                   aid_of=None, offscreen_of=None):
    """从 ``start`` 往下走，取「包含该点」的最小不可分割节点。

    访问器协议（六个纯函数，适配端各配一套）：

    - ``children_of(node)``   → 直接子级列表（异常折算成空）
    - ``rect_of(node)``       → ``(l, t, r, b)`` 或 None
    - ``name_of(node)``       → str（异常折算 ''）
    - ``type_of(node)``       → ControlTypeName 风格字符串（异常折算 ''）
    - ``aid_of(node)``        → AutomationId（异常折算 ''）；可省
    - ``offscreen_of(node)``  → 三态：True 隐藏 / False 可见 / ``None``
      未知（异常或访问器交回 None）。未知 ≠ 可见：不进镜像配对，也不
      冒充「可见孪生」—— 缺列的旧快照因此静默退回旧口径但**不误判**；可省

    返回 ``(best, depth, path, off)``：最优节点、相对 start 的深度、
    start→best 的路径（含两端）、best 所在支链的可见性三态（True 支链
    上有隐藏元素 / False 全确定可见 / None 链上有未知；含 start 自身）。
    活元素侧把 ``off`` 交给 :func:`ensure_visible` 做终点守门；树侧用
    ``path`` 做链优先展开。

    打分口径（两端共用，回溯取最优）：

      0. **镜像副本出局** —— 候选叶与确定可见的候选同键（降级链见模块
         总纲）且支链确定隐藏时整支让位；只影响配对成功的副本；
      1. **更深优先** —— 同点并列候选时，provider 少交的那段在最深处；
      2. **更小次之** —— 同深度挑面积小的（窄干扰格因此不敌真格）；
      3. **有名字垫底** —— 前两项打平时偏向可读的元素。
    """
    if start is None:
        return None, 0, [], False
    state = {'visited': 0}

    def _safe(fn, node, default):
        """访问器异常折算成 default —— 协议承诺对全部访问器生效。"""
        try:
            return fn(node)
        except Exception:
            return default

    def _type(node):
        return _safe(type_of, node, '')

    def _name(node):
        return _safe(name_of, node, '')

    def _rect(node):
        return _safe(rect_of, node, None)

    def _aid(node):
        return _safe(aid_of, node, '') if aid_of is not None else ''

    def _key(leaf):
        """镜像配对键：判据降级链在 :func:`pair_key`，这里只收口。"""
        return pair_key(_type(leaf), _aid(leaf), _name(leaf))

    def mirror_flags(leaves):
        """``[leaf, depth, path, off]`` 列表 → 每项的镜像副本位（0/1）。

        同键（见 :func:`_key`）的候选里同时存在「确定 on / 确定 off」
        两态时，off 的那份是隐藏镜像副本，整支出局；键缺失或可见性未知
        （off 为 ``None``）的不标 —— WebView2 谎报、缺列快照都不受影响。
        """
        if aid_of is None or offscreen_of is None:
            return [0] * len(leaves)
        keys = [_key(leaf) for leaf, _d, _p, _o in leaves]
        flags = []
        for i, (_leaf, _d, _p, off) in enumerate(leaves):
            if off is not True or keys[i] is None:
                flags.append(0)
            else:
                flags.append(1 if any(
                    keys[j] == keys[i] and leaves[j][3] is False
                    for j in range(len(leaves)) if j != i) else 0)
        return flags

    def _off(node):
        """节点自己的 IsOffscreen，三态：True 隐藏 / False 可见 /
        ``None`` 未知（读取失败或访问器交回 None）。未知 ≠ 可见：
        它不进镜像配对（豆包 39 节 ④），避免凭空造出「可见孪生」。"""
        if offscreen_of is None:
            return False
        try:
            v = offscreen_of(node)
        except Exception:
            return None
        if v is None:
            return None
        return bool(v)

    def walk(node, level):
        """返回 ``(leaf, depth, path, off)``；off 是该支链的三态可见性
        （含起点自身）。

        链式传播是刻意的：镜像层（任务管理器 ``clipped``）的可靠信号是
        「链上有隐藏元素」，叶子自身可能仍然报 False（真机实锤）。
        每个节点的 ``IsOffscreen`` 只在进入时读一次（live 侧是 COM
        属性往返，沿支链合并传上去，不在调用方重复读）。
        """
        state['visited'] += 1
        off_self = _off(node)
        if (level >= max_levels or state['visited'] >= budget
                or _type(node) not in CONTAINER_TYPES):
            return node, 0, [node], off_self
        prect = _rect(node)
        if not has_area(prect):
            return node, 0, [node], off_self
        try:
            kids = children_of(node)
        except Exception:
            return node, 0, [node], off_self
        containing = []
        for kid in kids or ():
            if state['visited'] >= budget:
                break
            krect = _rect(kid)
            if not has_area(krect) or not contains_point(krect, x, y):
                continue
            containing.append((kid, krect))
        if not containing:
            return node, 0, [node], off_self
        if (len(containing) == 1 and _type(containing[0][0]) in LABEL_TYPES
                and area(containing[0][1]) >= 0.95 * area(prect)):
            return node, 0, [node], off_self
        ordered = sorted(containing, key=lambda kv: area(kv[1]))
        results = [walk(kid, level + 1) for kid, _kr in ordered]
        flags = mirror_flags(results)
        best, best_score, best_path = node, None, [node]
        best_off = off_self
        for (kid, krect), (leaf, depth, path, koff), hidden in zip(
                ordered, results, flags):
            # leaf is kid（非容器早退，最常见情形）时矩形已在手，
            # 不再为它多付一次 BoundingRectangle 往返。
            lrect = krect if leaf is kid else (_rect(leaf) or krect)
            named = 1 if _name(leaf) else 0
            score = ((1 - hidden), depth + 1, -area(lrect), named)
            if best_score is None or score > best_score:
                best, best_score, best_path = leaf, score, [node] + path
                best_off = koff
        return (best, (best_score[1] if best_score else 0), best_path,
                merge_off(off_self, best_off))

    return walk(start, 0)


def ensure_visible(start, x, y, descend, parent_of, off_of, rect_of,
                   max_up=12):
    """终点守门：拾取结果整支「确定隐藏」时，往可见处重选。

    镜像让位只在下钻比较层生效；provider 的 ``ElementProviderFromPoint``
    直接交回隐藏镜像格本身时（起点即叶子、非容器，:func:`atomic_descend`
    没有比较机会），下钻整支都在隐藏层 —— tooltip 报的名字是对的（镜像
    格同 aid），描边画出来却和用户看到的内容错位（任务管理器名称格
    真机实锤）。这就是总纲里「分不出真假时绝不误杀」的兜底面：下钻
    没机会分真假，守门在终点验。

    触发条件是**双通道**的：``descend`` 交回 ``off=True``（含起点自身），
    或起点祖先链上有确定隐藏 —— 后者必须有，因为镜像格叶子自身可能
    谎报 ``IsOffscreen=False``（任务管理器真机实锤），而下钻从起点
    出发看不到祖先。触发后沿 ``parent_of`` 上爬，找最近「确定可见
    （``off_of`` 交 False）且矩形包含拾取点」的祖先重钻一次，下钻比较
    层的同键让位会选出可见孪生。

    一次爬链同时完成验链与找落点；``off_of`` 交 ``None``（未知）的
    祖先跳过但不终止：缺可见性证据的层级不冒充可见，也不挡住更上层
    可能存在的可见现场。重钻结果仍整支隐藏（全员谎报的宿主没有确定
    可见的替身）、找不到可见祖先、或重钻没有交出**严格小于**祖先的
    结果（祖先没有包含点的可见内容时 descend 交回祖先自身 —— 屏幕
    外镜像格的父链会爬到桌面级，面积相等即拒绝，绝不把守门变成
    「交回全屏无关元素」）时，**维持原 best** —— 口径与旧版完全一致，
    绝不因为守门把谎报宿主的真叶子弄丢。
    """
    best, depth, path, off = descend(start)
    if best is None:
        return best, depth, path, off

    def _safe(fn, node, default):
        """访问器异常折算成 default —— 与 :func:`atomic_descend` 同一协议。

        守门跑在悬停线程里（高频、跨进程）：一次 `IsOffscreen` 读取撞上
        provider 崩掉/关窗，不能让异常冒到调用方把整次悬停流程掐了。
        未知按 ``None`` 处理（不冒充可见、也不挡住更上层的可见现场）。
        """
        try:
            return fn(node)
        except Exception:                     # noqa: BLE001
            return default

    hidden = off is True
    anc = None
    cur = start
    for _ in range(max_up):
        cur = _safe(parent_of, cur, None)
        if cur is None:
            break
        o = _safe(off_of, cur, None)
        if o is True:
            hidden = True
        elif o is False and anc is None:
            r = _safe(rect_of, cur, None)
            if has_area(r) and contains_point(r, x, y):
                anc = cur
                if hidden:
                    break
    if not hidden or anc is None:
        return best, depth, path, off
    best2, depth2, path2, off2 = descend(anc)
    anc_area = area(_safe(rect_of, anc, None))
    if (off2 is not True and best2 is not anc
            and area(_safe(rect_of, best2, None)) < anc_area):
        return best2, depth2, path2, off2
    return best, depth, path, off
