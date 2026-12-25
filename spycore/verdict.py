"""镜像裁决 —— 单一事实来源（证据进，裁决出）。

这一类问题的同一句总纲（见 :mod:`spycore.atomic`）：**看得见的优先，
分不出真假绝不误杀**。过去它的三个落点各配各的判据：按点拾取在下钻
比较层做镜像让位，树侧选中重定向自带一份支链三态，树显示打标又得再
解释一遍「什么算镜像」—— 每个补丁重新实现一次，就是创可贴。

模块化后只有一个裁决模块：给它一套证据访问器（parent/children/签名/
可见性三态/矩形），它对每个节点一次性给出裁决，消费者只许问两个问题：

- :meth:`VerdictIndex.state` → ``REAL`` / ``SHADOW`` / ``UNKNOWN``
  —— 这个节点是不是镜像影子（支链上有确定隐藏元素）；
- :meth:`VerdictIndex.twin` → 真身行 id 或 ``None`` —— 影子的可见
  真身在哪儿（结构签名配对，找不到绝不指鹿为马）。

树显示打标、选中重定向走快照表索引；按点拾取是流式下钻（拿不到全表
建不了索引），共用同一套原语（:func:`pair_key`、:func:`merge_off`、
几何函数）但实例独立 —— 同一把钥匙，不共用锁体。

裁决口径（与历史补丁逐字一致，只收编不换语义）：

1. 支链三态：沿 ``parent_of`` 上爬合并 ``off_of`` —— 任一确定隐藏
   → ``SHADOW``；否则有未知 → ``UNKNOWN``；全确定可见 → ``REAL``。
   未知 ≠ 可见：不进配对、不冒充真身（WebView2 谎报、缺列旧快照
   因此天然不触发）；
   **容器谎言降级**（2026-12-06 新）：链上的 off=True 祖先若自己的
   矩形存在但零面积（Chromium 网页框架的可视根容器实测：
   ``GroupControl aid='root'`` off=True、rect=(0,0,0,0)，而其子级全部
   带真实矩形在屏上），是证据自相矛盾的容器谎言 —— 不给整支判死，
   链上继续找真证据：只降级为 ``UNKNOWN``（不冒充可见、也不灰显）。
   真镜像支（任务管理器 clipped 层）的隐藏元素有自己的矩形（哪怕
   错位），矩形证据缺席（离线快照）时维持原口径判 ``SHADOW``；
2. 真身配对靠**结构签名**，不靠矩形：镜像层的行布局与真实列表布局
   错位（真机实锤：镜像格压在父行显示带上，与真身矩形交集为 0）。
   主判据把起点到隐藏段顶的路径记成 ``(类型, 名称)`` 签名序列，从
   段顶父级锚逐层下走 —— 每层只允许恰好一个「支链确定可见」的同
   签名子级，多、少、有未知一律放弃。不比 aid：镜像副本是 provider
   的另一次测量，RuntimeId 代次与真身不同（真机实锤
   ``64:1326401`` vs ``64:1326601``），aid 相等反而配不上；
3. 兜底（签名段整段比对 + 矩形正面积相交，交大者优先）只覆盖
   「镜像层复制了宿主自己内容」这一种布局。签名段整段比对是防误配
   的关键：镜像格压在别的行上时，别的行的祖先签名对不上，绝不会把
   A 行的镜像格改选成 B 行的真格；
4. 找不到真身（子行未渲染、目标程序只交隐藏副本）→ ``None``。
"""
from __future__ import annotations

Rect = tuple[int, int, int, int]

#: 裁决三态。真实节点（支链全确定可见）、镜像影子（支链上有确定
#: 隐藏元素）、证据不足（链上有未知 —— 不许冒充前两者）。
REAL = 'real'
SHADOW = 'shadow'
UNKNOWN = 'unknown'


def has_area(rect):
    """矩形有面积才参与几何判定。"""
    return bool(rect) and rect[2] > rect[0] and rect[3] > rect[1]


def area(rect):
    return (rect[2] - rect[0]) * (rect[3] - rect[1]) if has_area(rect) else 0


def _overlap_area(a, b):
    """两矩形正面积交集；不相交为 0。"""
    left, top = max(a[0], b[0]), max(a[1], b[1])
    right, bottom = min(a[2], b[2]), min(a[3], b[3])
    if right <= left or bottom <= top:
        return 0
    return (right - left) * (bottom - top)


def pair_key(type_, aid, name):
    """镜像配对键（判据降级链，豆包 39 节 B 例）：aid 非空 →
    ``(type, aid)``；aid 空而名字非空 → ``(type, name)``；两者
    都空 → ``None``，**不进镜像配对**。空 aid 在 UIA 里是多数，
    放行就会退化成「同型即镜像」，把真目标挤给装饰元素。

    模块级纯函数：下钻比较层（:func:`spycore.atomic.atomic_descend`）
    与裁决索引（:class:`VerdictIndex`）共用同一把钥匙 —— 同一类病灶
    不许各配各的。
    """
    if not type_:
        return None
    if aid:
        return (type_, aid)
    if name:
        return (type_, name)
    return None


def merge_off(a, b):
    """支链可见性三态合并：任一真 off → True；否则有未知 → ``None``；
    全确定可见 → False。未知不许冒充「可见孪生」。"""
    if a is True or b is True:
        return True
    if a is None or b is None:
        return None
    return False


class VerdictIndex:
    """证据访问器 → 每节点裁决（懒计算 + 缓存）。

    访问器协议与 :func:`spycore.atomic.atomic_descend` 的六访问器一致
    （同一套证据口径，不许两端各造一套）：

    - ``parent_of(nid)``  → 父 id 或 None
    - ``children_of(nid)`` → 直接子级列表（真身结构下走用；不传则
      兜底判据仍可用）
    - ``iter_nodes()``    → 全部节点 id（兜底扫描用；不传则只有主判据）
    - ``type_of`` / ``name_of`` / ``aid_of`` → 签名三件套（异常折算 ''）
    - ``off_of(nid)``     → 三态：True 隐藏 / False 可见 / None 未知
    - ``rect_of(nid)``    → ``(l, t, r, b)`` 或 None（兜底判据用）

    快照表不可变时可长期持有；表会长（活树补载）时由适配端负责失效
    重建 —— 本模块只管「给定证据，裁决一致」。
    """

    def __init__(self, *, parent_of, type_of, name_of, off_of,
                 children_of=None, iter_nodes=None, aid_of=None,
                 rect_of=None, max_up=64):
        self._parent_of = parent_of
        self._children_of = children_of
        self._iter_nodes = iter_nodes
        self._type_of = type_of
        self._name_of = name_of
        self._aid_of = aid_of
        self._off_of = off_of
        self._rect_of = rect_of
        self._max_up = max_up
        self._state = {}
        self._twin = {}
        self._chain_bucket = {}
        self._sigs = {}

    def _safe(self, fn, node, default):
        try:
            return fn(node)
        except Exception:
            return default

    def _sig(self, node):
        """节点签名 ``(类型, 名称)``，按节点缓存。

        签名在同一个索引实例里不会变，但结构判据对每一层都拿子级逐个比签名：
        任务管理器一次整树打标实测问了 25 万次 ``_sig``（每行 59 次），
        每次都是两次访问器 + try/except。缓存后同一批问法只剩几千次真算。
        """
        if node is None:
            return ('', '')
        got = self._sigs.get(node)
        if got is None:
            got = (self._safe(self._type_of, node, ''),
                   self._safe(self._name_of, node, ''))
            self._sigs[node] = got
        return got

    def _container_lie(self, node):
        """off=True 但矩形存在且零面积 → 容器谎言。

        真镜像支的隐藏元素有自己的矩形（哪怕错位）；网页框架的可视根
        容器（Chromium 实测 ``GroupControl aid='root'``）把「自己不可见」
        报得斩钉截铁、矩形却是 (0,0,0,0)，而它的子级全部带着真实矩形
        在屏上 —— 证据自相矛盾。矩形证据缺席（离线快照/读不出）不算
        谎言，维持原口径判死。
        """
        if self._rect_of is None:
            return False
        r = self._safe(self._rect_of, node, None)
        return r is not None and not has_area(r)

    def state(self, nid):
        """支链裁决（含 nid 自身，结果缓存）：``SHADOW`` / ``REAL`` /
        ``UNKNOWN``。链上的 off=True 祖先若是零矩形容器谎言（见
        :meth:`_container_lie`），不判死，继续上爬找真证据。"""
        got = self._state.get(nid, ('missing',))
        if got[0] != 'missing':
            return got[1]
        merged = False
        lied = False
        cur = nid
        for _ in range(self._max_up):
            if cur is None:
                break
            if cur != nid:
                # 祖先的支链结论已经算过就直接借用：state(cur) 的定义就是
                # 「cur 及其以上有没有确定的 off」，与本轮剩下的问题同义。
                # 省掉的不是一次字典查询，而是每一行都把根那条链重走一遍 ——
                # 整树打标时这是 4100 行 × 深度 的重复运算（实测 twin 单次
                # 90 µs，其中绝大部分花在这条上爬链上）。
                known = self._state.get(cur, ('missing',))
                if known[0] != 'missing':
                    if known[1] == SHADOW:
                        merged = True
                    elif known[1] == UNKNOWN and merged is False:
                        merged = None
                    break
            o = self._safe(self._off_of, cur, None)
            if o is True:
                if self._container_lie(cur):
                    lied = True            # 容器谎言：不定死，继续找真证据
                else:
                    merged = True
                    break
            if o is None:
                merged = None
            nxt = self._safe(self._parent_of, cur, None)
            if nxt == cur:
                cur = None
                break
            cur = nxt
        if merged is True:                 # 上面 break 出来时才可能为 True
            verdict_state = SHADOW
        elif lied:
            # 链上只剩容器谎言：证据矛盾 → 未知（不冒充可见，也不灰显）
            verdict_state = UNKNOWN
        elif merged is None:
            verdict_state = UNKNOWN
        else:
            verdict_state = REAL           # 全链确定可见
        self._state[nid] = ('done', verdict_state)
        return verdict_state

    def is_shadow(self, nid):
        """这个节点整支确定隐藏吗（镜像影子的展示层判据）。"""
        return self.state(nid) == SHADOW

    def twin(self, nid):
        """镜像影子的可见真身；分不出就 ``None``。

        只有 ``SHADOW`` 才找：真身不动、证据不足不猜。判据见模块
        文档 2/3/4 条。结果缓存：整树打标会就同一行问好几遍，判据是纯表
        运算，问两遍不产生任何新证据。
        """
        if nid is None:
            return None
        got = self._twin.get(nid, ('missing',))
        if got[0] != 'missing':
            return got[1]
        found = self._find_twin(nid)
        self._twin[nid] = ('done', found)
        return found

    def _chain_candidates(self, n, chain):
        """兜底候选：往上 ``n`` 层签名段**恰好等于** ``chain`` 的可见行。

        兜底原来只拿 ``chain[0]`` 一个签名取桶，再把祖先段逐行比一遍 ——
        任务管理器里 ``EditControl '内存'`` 这一桶就几百行，3800 个影子逐行
        全扫，实测单次 twin 90 µs、整树打标 330 ms，全耗在这条线性扫上。

        候选的判据本来就是「自身签名 + 往上 n-1 层父签名」，与长度绑定；
        按（段长, 段元组）建一次索引，查询退化成字典命中。判据、优先级、
        矩形 tie-break 都不变，只是候选集合从「粗桶」换成「恰好合格的那批」。
        """
        bucket = self._chain_bucket.get(n)
        if bucket is None:
            bucket = {}
            for cand in (self._iter_nodes() or ()):
                if self.state(cand) != REAL:
                    continue
                seg = []
                cur = cand
                for _ in range(n):
                    if cur is None:
                        break
                    seg.append(self._sig(cur))
                    cur = self._safe(self._parent_of, cur, None)
                if len(seg) == n:
                    bucket.setdefault(tuple(seg), []).append(cand)
            self._chain_bucket[n] = bucket
        return bucket.get(tuple(chain), ())

    def _find_twin(self, nid):
        if self.state(nid) != SHADOW:
            return None
        start = nid
        max_up = self._max_up

        # 隐藏连续段：跳过谎报可见的尾段，收连续 True 段到段顶
        nodes_up = []
        run_top = None
        seen_true = False
        cur = start
        for _ in range(max_up):
            if cur is None:
                break
            o = self._safe(self._off_of, cur, None)
            nodes_up.append(cur)
            if o is True:
                seen_true = True
                run_top = cur
            elif seen_true:
                break            # 段顶上方的第一个非隐藏层：锚在它下面
            nxt = self._safe(self._parent_of, cur, None)
            if nxt == cur:
                break
            cur = nxt
        if run_top is None:
            return None

        top_at = nodes_up.index(run_top)
        # 镜像容器的两种真实布局，都逐层严格比对、都要求「恰好一个」：
        #
        # * **A 包裹型**（任务管理器实测：真实行 → ``Pane ''`` 镜像壳 →
        #   ``TreeItem '窗口: X'`` → ``Pane '行详细信息'`` → ``Edit``）：镜像
        #   内容被塞进一个真实支里**没有对应层**的壳下面，壳的子级就是真实
        #   内容的同级副本 —— 所以从 ``parent(run_top)`` 往下走时，第一层要比
        #   的是「壳的子级」（``sigs_seg``，不含壳自身）。
        # * **B 对偶型**（单元夹具：真实行 → ``TreeItem '窗口: dist'``，
        #   旁边挂着 ``Pane 'clipped'`` 镜像壳包着同一组内容）：壳自己在真实
        #   支里有同签名兄弟 —— 这时第一步要比的是「壳自己的签名」
        #   （``sigs_path``，含壳自身）；少了它整体错开一层，一条也配不上。
        #
        # 两种形状都试，先 A 后 B（A 是实测量最多的那种）；任一条命中即返回，
        # 两条都不命中才算「分不出真假」，交兜底或返回 None。审计前只实现了
        # A，实测任务管理器 3546 个影子 A 命中 0、40 个配对全靠几何兜底 ——
        # 与模块文档「靠结构签名，不靠矩形」相反，B 补上后结构判据才真的生效。
        sigs_seg = [self._sig(n) for n in nodes_up[:top_at]]
        sigs_path = sigs_seg + [self._sig(run_top)]

        anchor = self._safe(self._parent_of, run_top, None)
        if anchor is not None and self._children_of is not None:
            for sigs in (sigs_seg, sigs_path):
                if not sigs:
                    continue
                cur = anchor
                ok = True
                for sig in reversed(sigs):
                    kids = self._safe(self._children_of, cur, None)
                    matches = [k for k in (kids or ())
                               if self._sig(k) == sig and self.state(k) == REAL]
                    if len(matches) != 1:
                        ok = False
                        break
                    cur = matches[0]
                if ok:
                    return cur

        # 兜底：签名段整段比对 + 矩形正面积相交（覆盖「副本压着真身」布局）
        if not sigs_seg:
            return None
        if self._iter_nodes is None or self._rect_of is None:
            return None
        mrect = self._safe(self._rect_of, start, None)
        if not has_area(mrect):
            return None
        best, best_hit, best_area = None, 0, None
        for cand in self._chain_candidates(len(sigs_seg), sigs_seg):
            if cand == start or self.state(cand) != REAL:
                continue
            r = self._safe(self._rect_of, cand, None)
            hit = _overlap_area(mrect, r)
            if hit <= 0:
                continue
            a = area(r)
            if hit > best_hit or (hit == best_hit and best is not None
                                  and a < best_area):
                best, best_hit, best_area = cand, hit, a
        return best
