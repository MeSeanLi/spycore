"""自建定位解释器：把「逐层计划」在当前桌面上走成元素。

这是 NewUIA 里唯一负责「按定位符找东西」的地方。老包（uiautomation）的
做法是构造一串惰性代理、最后用 ``Exists()`` 逼它走一遍；这里直接、显式地
按层搜索，同一层只发一次原生命令。

**计划形态**（由 ``gcs.verify_probe`` 的 ast 白名单产出，不在这里解析文本）::

    [('WindowControl', {'Name': '计算器', 'searchDepth': 2}),
     ('ButtonControl', {'AutomationId': 'num5Button', 'foundIndex': 1})]

**语义**（本层自己定义，不复制老包的隐式规则）

* 第 1 层从桌面根找；之后每层在**上一层命中的那个元素**的子树里找；
* ``searchDepth`` / ``Depth`` = 相对上一层的最大层数：1 只看直接子级，
  省略 / 0 / 0xFFFFFFFF 表示不限；
* 精确属性（``Name`` / ``ClassName`` / ``AutomationId`` / ``ControlType``）
  全部下推给 provider 的 ``FindAll`` / ``FindFirst``；``SubName``（子串）与
  ``RegexName``（正则）只能本地过滤，必须走 ``find_all``；
* ``foundIndex`` 从 **1** 数（0 视同 1）；负数为从末尾数（-1 = 最后一个）；
* 只要一个命中且没有本地过滤条件时走 ``find_first``：一次往返，不枚举整批。

**限深搜索怎么走（2026-12-25 按实测重写）**

老实现「有限深就逐层 ``children()`` 展开」有两个实测出来的毛病，用户报的
「原版 27.1 ms / NewUIA 922.5 ms（约 34 倍）」就是它造成的：

1. 顶层那一层用 ``FindAll(Children)`` 枚举桌面根的全部窗口。这台机器上
   **桌面根的 ``FindAll(Children)`` 单次就要 870~890 ms**（只问 ``Length``
   也是 872 ms，跟条件、跟缓存都无关），而 ``FindFirst(Children)`` 只要
   9.7 ms —— 一次搜索就白花 860 ms；
2. 每个节点发一次 ``FindAllBuildCache(Children, 16 属性)``。同一个 Chrome 窗口
   17 层 573 个节点：逐层展开 245 ms，而 provider 侧一次
   ``FindAll(Descendants, 条件)`` 只要 36.7 ms（带 16 属性缓存则 119.7 ms）。
   老包之所以快，是它用 ``TreeWalker`` 一个节点发一次调用、命中即停。

现在的顺序是「先试一次往返，不行再逐层展开」：

* ``Depth == 1`` 且只要第 1 个：``FindFirst(Children, 条件)``，一次往返；
* ``Depth > 1``：先做一次 ``FindAll(Descendants, 条件)``（**不带**缓存请求，
  实测快 3 倍），再对**唯一命中**沿父链数层数（每步 0.07~0.36 ms）做深度校验。
  只有当窗口内候选**恰好一个**时才采纳 —— provider 返回的后代顺序**不是**树
  先序（实测 Chrome 573 个节点第 5 个就对不上），多命中时按它数 ``foundIndex``
  会整体错位，所以多命中一律退回逐层展开，宁可慢也不能错；
* 桌面根**禁止** Descendants 搜索（等于把整个桌面翻一遍，mmc 那种宿主实测
  8~11 s），那层只走 ``FindFirst(Children)`` / 逐层展开；
* 控件视图一条都没有时直接走 raw 视图兜底，不再重复扫一遍控件视图。

**为什么不用老包的 ``Exists()``**：它把「等窗口出现」和「定位符复核」混成
一件事（重试、超时、可见性判断都掺在里面），复核想知道的只是「现在这条链
落到哪儿」。分开之后，等待由调用方的预算控制，这里只回答一次搜索的结果。
"""
from __future__ import annotations

#: 公开面（0.3.1 起显式声明；改/删要走 README 的弃用流程）。
__all__ = [
    'LocatorError',
    'Level',
    'WalkResult',
    'LayerDiag',
    'MISS',
    'BAD_PLAN',
    'BUDGET',
    'DIAG_DEPTH',
    'DIAG_GAVE_UP',
    'DIAG_INDEX',
    'parse',
    'find_all',
    'find_one',
    'level_of',
    'diagnose',
    'walk',
]

import re
import time

from . import diag
from .props import (CONTROL_TYPE_IDS, CONTROL_TYPE_LEGACY_IDS,
                    CONTROL_TYPE_LEGACY_NAMES, control_type_id)
from .runtime import SCOPE_CHILDREN, SCOPE_DESCENDANTS

#: 一层计划里允许出现的参数名（与 gcs.verify.UIA_SEARCH_PARAMS 同源）。
LEVEL_PROPS = frozenset({
    'Name', 'AutomationId', 'ClassName', 'ControlType', 'foundIndex',
    'Depth', 'searchDepth', 'SubName', 'RegexName', 'searchInterval',
})

#: provider 的「不限深度」写法。
UNBOUNDED = 0xFFFFFFFF

#: raw 视图兜底扫描的限时（秒）。控件视图 miss 时才走这条路：建树是 raw，
#: 落在非控件壳层下面的控件只有在 raw 里才看得见。整窗 raw 走一遍是几千次
#: 跨进程调用，所以给它一个上限 —— 超时交回已找到的，不把复核拖成秒级卡死。
RAW_FALLBACK_BUDGET = 2.0

#: 「一次 Descendants + 父链校验」这条快路最多认几个候选。超过这个数说明
#: 条件太宽（多半只给了控件类型），光是父链校验就比逐层展开更贵，且还会因为
#: 「多命中要按树序」退回全枚举，白花一次搜索。实测 Chrome 573 个后代一次
#: Descendants 约 37 ms，所以这个上限放宽一点也不亏。
PROBE_MAX_HITS = 8

#: depth>1 且 foundIndex=1 时，先用 raw 先序 DFS 早停的短预算（秒）。
#: 生成侧的 Depth/foundIndex 都按 raw 视图计算，目标靠前时只展开沿途父节点
#: （任务管理器深层 HeaderItem 实测约 35ms），而 provider 的
#: FindAll(Descendants) 即使只命中一个也要全树扫描（同场景约 630ms）。
#: 超时或未命中就退回 probe + 双视图兜底，最终结果不变，只多花这点预算。
RAW_FAST_BUDGET = 0.12

#: 结果码：调用方据此拼本地化文案，这里不碰 i18n。
MISS = 'miss'              # 某一层没找到
BAD_PLAN = 'bad_plan'      # 计划本身不可执行（未知参数/未知控件类型）
ERROR = 'error'            # provider 报错
#: 预算在链尾之前就用完了：**没走到尾**，不是「命中了这一层」。与 MISS 分开
#: 是判级的根：拿半路的落点当结论，会把「没验完」说成「点到的不是它」。
BUDGET = 'budget'

class LocatorError(Exception):
    """计划不合法（不是「没找到」，是「这条计划没法执行」）。"""

class Level:
    """一层搜索条件：控件类型 + 身份属性 + 序号 + 深度。"""

    __slots__ = ('control_type', 'name', 'class_name', 'automation_id',
                 'sub_name', 'regex_name', 'found_index', 'depth')

    def __init__(self, control_type=None, name=None, class_name=None,
                 automation_id=None, sub_name=None, regex_name=None,
                 found_index=1, depth=0):
        self.control_type = control_type
        self.name = name
        self.class_name = class_name
        self.automation_id = automation_id
        self.sub_name = sub_name
        self.regex_name = regex_name
        self.found_index = found_index
        self.depth = depth

    # ---------------------------------------------------------------- 判定

    @property
    def needs_filter(self) -> bool:
        """是否需要在本地再筛一遍（正则/子串只能本地做）。"""
        return self.sub_name is not None or self.regex_name is not None

    def exact(self) -> dict:
        """能下推给 provider 的精确认真条件。"""
        kwargs = {}
        if self.name is not None:
            kwargs['name'] = self.name
        if self.class_name is not None:
            kwargs['class_name'] = self.class_name
        if self.automation_id is not None:
            kwargs['automation_id'] = self.automation_id
        if self.control_type is not None:
            kwargs['control_type'] = self.control_type
        return kwargs

    def matches(self, element) -> bool:
        """本地过滤：精确字段已在条件里，这里只补子串/正则。"""
        if not self.needs_filter:
            return True
        name = element.name or ''
        if self.sub_name is not None and self.sub_name not in name:
            return False
        if self.regex_name is not None and not self.regex_name.search(name):
            return False
        return True

    def __repr__(self):
        bits = [f'type={self.control_type}', f'name={self.name!r}']
        if self.sub_name is not None:
            bits.append(f'sub={self.sub_name!r}')
        if self.regex_name is not None:
            bits.append(f're={self.regex_name.pattern!r}')
        if self.found_index != 1:
            bits.append(f'index={self.found_index}')
        if self.depth:
            bits.append(f'depth={self.depth}')
        return 'Level(' + ', '.join(bits) + ')'

    def label(self) -> str:
        """给人看的一层名字：``TextControl(Name='x', Depth=36)``。

        报「第几层断了」时必须把这层长什么样一起说出来 —— 只说「第 2 层」，
        用户还得自己去数链上有几层。
        """
        if self.control_type is None:
            ctor = 'Control'
        else:
            ctor = CONTROL_TYPE_LEGACY_NAMES.get(
                self.control_type, 'Control(%d)' % self.control_type)
        bits = []
        if self.name is not None:
            bits.append('Name=%r' % self.name)
        if self.automation_id is not None:
            bits.append('AutomationId=%r' % self.automation_id)
        if self.class_name is not None:
            bits.append('ClassName=%r' % self.class_name)
        if self.sub_name is not None:
            bits.append('SubName=%r' % self.sub_name)
        if self.regex_name is not None:
            bits.append('RegexName=%r' % self.regex_name.pattern)
        if self.found_index != 1:
            bits.append('foundIndex=%d' % self.found_index)
        if self.depth:
            bits.append('Depth=%d' % self.depth)
        return ctor + '(' + ', '.join(bits) + ')'

def _control_type_of(ctor: str, props: dict) -> int | None:
    """把「构造名 / ControlType 参数」翻成控件类型号。

    认三种写法：老包拼法 ``ButtonControl``、UIA 标准名 ``Button``、
    数字 id 与数字字符串。``Control`` 是「不限类型」，返回 None。
    """
    raw = props.get('ControlType')
    if raw is not None:
        return _as_type_id(raw)
    if ctor in ('Control', 'ControlControl', ''):
        return None
    if ctor in CONTROL_TYPE_LEGACY_IDS:
        return CONTROL_TYPE_LEGACY_IDS[ctor]
    if ctor in CONTROL_TYPE_IDS:
        return CONTROL_TYPE_IDS[ctor]
    stem = ctor[:-len('Control')] if ctor.endswith('Control') else ctor
    if stem in CONTROL_TYPE_IDS:
        return CONTROL_TYPE_IDS[stem]
    raise LocatorError(f'未知控件类型 {ctor!r}')

def _as_type_id(value) -> int | None:
    if isinstance(value, bool):
        raise LocatorError('ControlType 不接受布尔值')
    if isinstance(value, int):
        return value or None
    text = str(value).strip()
    if text.isdigit():
        return int(text) or None
    if text in CONTROL_TYPE_LEGACY_IDS:
        return CONTROL_TYPE_LEGACY_IDS[text]
    type_id = control_type_id(text)
    # ``control_type_id()`` 对未知名字**返回 0 而不抛**（老包抛 ``KeyError``）。
    # 只写 ``except KeyError`` 永远不会触发，拼错的类型名会变成「条件被悄悄丢掉」，
    # 搜出来的东西跟要求无关，比直接报错难查得多。判零就放在这里，是所有入口
    # （``parse`` / ``level_of`` / ``find_one`` …）的公共咽喉。
    if not type_id:
        raise LocatorError(f'未知控件类型 {value!r}')
    return type_id

def _as_index(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise LocatorError('foundIndex 必须是整数')
    return value

def _as_depth(props: dict) -> int:
    """深度上限：``searchDepth`` 优先，其次 ``Depth``；0/UNBOUNDED 视为不限。"""
    for key in ('searchDepth', 'Depth'):
        if key in props:
            value = props[key]
            if isinstance(value, bool) or not isinstance(value, int):
                raise LocatorError(f'{key} 必须是整数')
            if value <= 0 or value >= UNBOUNDED:
                return 0
            return value
    return 0

def parse(plan) -> tuple[Level, ...]:
    """把 ast 计划翻成 :class:`Level` 序列；不合法的计划抛 :class:`LocatorError`。"""
    levels = []
    for item in plan:
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            raise LocatorError(f'计划项不是 (构造名, 参数) 二元组：{item!r}')
        ctor, props = item
        props = dict(props or {})
        unknown = set(props) - LEVEL_PROPS
        if unknown:
            raise LocatorError('不支持的搜索参数：' + '、'.join(sorted(unknown)))
        name = props.get('Name')
        if name is not None and not isinstance(name, str):
            raise LocatorError('Name 必须是字符串')
        sub_name = props.get('SubName')
        if sub_name is not None and not isinstance(sub_name, str):
            raise LocatorError('SubName 必须是字符串')
        regex_name = props.get('RegexName')
        if regex_name is not None:
            try:
                regex_name = re.compile(regex_name, re.IGNORECASE)
            except (re.error, TypeError) as exc:
                raise LocatorError(f'RegexName 不是合法正则：{exc}') from None
        levels.append(Level(
            control_type=_control_type_of(ctor, props),
            name=name,
            class_name=props.get('ClassName'),
            automation_id=props.get('AutomationId'),
            sub_name=sub_name,
            regex_name=regex_name,
            found_index=_as_index(props.get('foundIndex', 1)),
            depth=_as_depth(props),
        ))
    if not levels:
        raise LocatorError('计划为空')
    return tuple(levels)

# -------------------------------------------------------------------- 搜索

def _pick(found: list, index: int):
    """按 ``foundIndex``（1 起，负数从末尾）取一个；越界返回 None。"""
    if not found:
        return None
    if index == 0:
        index = 1
    if index < 0:
        index = len(found) + index + 1
    if index < 1 or index > len(found):
        return None
    return found[index - 1]

def _bounded_search(parent, level: Level, deadline: float | None, *, collect_all: bool = False):
    """有限深度搜索：逐层展开直接子级，命中到就停（先序）。

    这是**兜底**路径，不是首选：一次往返的快路（``_probe_candidates``）不成立
    时才用它，比如条件太宽（候选超过 ``PROBE_MAX_HITS``）、窗口内有多个候选
    需要按树序取 ``foundIndex``、或者父级正好是桌面根。

    成本口径（实测，Chrome 17 层 573 节点）：每个节点一次
    ``FindAllBuildCache(Children, 16 属性)``，整片 245 ms；桌面根那一层单次就要
    870 ms —— 所以能用一次 ``Descendants`` 的地方不要落到这里。

    视图口径分两趟，先快后准：
      ① 控件视图（``children()``，一次 ``FindAllBuildCache`` 拿整层）：绝大多数
         窗口一趟就命中，这是复核的常态；
      ② 命中不了**或没数够**才用 raw 视图（walker 逐个走）重来一遍。建树走的是
         raw 视图，``FindAll`` 走的控件视图会**看不见非控件元素下面的控件** ——
         实测任务管理器的 ``AutomationId='apptab_tables'`` 在树上、``FindAll`` 里
         0 条，这种链用控件视图永远验不过。慢一趟只发生在「本来就要报红」的路径上。

    「没数够」这条是审计补的：``foundIndex=3, Depth=3`` 只数到 1 个时，旧实现
    `if found: return found` 直接交回 1 个，调用方照样报「没找到」。现在两趟取
    命中多的那一份（一样多时信控件视图，顺序与它一致）。

    ``collect_all=True`` 是给 :func:`find_all` 用的：要的是深度窗口内**全部**
    命中，不是第 ``foundIndex`` 个。这条以前没分家，``find_all(searchDepth=5)``
    只会回 1 条（`foundIndex` 默认 1 就早停了），跟「无限深那条路回全量」自相
    矛盾（0.2.16 修）。
    """
    target = None if collect_all else max(1, level.found_index)
    found = _scan(parent, level, deadline, raw=False, collect_all=collect_all)
    if target is not None and len(found) >= target:
        return found
    # ``collect_all`` 时没有「够了」这条早停线，所以 raw 这一趟是**必跑**的：
    # 控件视图只是 raw 的子集（非控件壳层下面的控件它看不见），不比对就等于
    # 少收。代价是限深 ``find_all`` 要多扫一趟，换来「收全」与 find_one 的
    # 「只要第 N 个」两条语义各自干净。
    raw_found = _scan(parent, level, deadline, raw=True, collect_all=collect_all)
    return raw_found if len(raw_found) > len(found) else found

def _scan(parent, level: Level, deadline: float | None, *, raw: bool,
          collect_all: bool = False):
    """在 ``parent`` 下按**深度上限内的先序遍历**收集这一层的全部命中。

    三个语义必须和建树时一致，否则「按树生成的链」复核必然翻车：

    1. **先序（DFS）**，不是逐层（BFS）。树的行序就是先序，捕获时的
       ``foundIndex`` 也是按行序数的；用 BFS 数，跨层的第 N 个和第 N 个对
       不上。实测任务管理器的 ``foundIndex`` 链就是这么错的。
    2. **收满整个深度窗口**，不能「第一层有命中就停」。``Depth=3,
       foundIndex=3`` 要求在 3 层内数满 3 个，早停只会数到 1 个，然后报
       「没找到」—— 用户看到的就是「控件明明在，验证说没有」。
    3. 命中数够 ``found_index`` 就可以收工：再往深走只会更慢，不会改变答案。
       ``collect_all=True`` 时不早停，收满整个窗口（``find_all`` 的 raw 兜底
       用：要的是全部命中，不是第 N 个）。
    """
    exact = level.exact()
    def kids(element):
        return element.raw_children() if raw else element.children(cached=True)

    target = None if collect_all else max(1, level.found_index)
    limit = level.depth
    found = []

    def enough():
        return target is not None and len(found) >= target

    def timed_out():
        return deadline is not None and time.monotonic() > deadline

    def walk(element, depth):
        if enough() or timed_out():
            return
        try:
            children = kids(element)
        except Exception:                     # noqa: BLE001  单个分支断了不放弃整棵
            return
        for child in children:
            if _matches_exact(child, exact) and level.matches(child):
                found.append(child)
                if enough():
                    return
            if limit <= 0 or depth + 1 < limit:
                walk(child, depth + 1)
                if enough():
                    return

    walk(parent, 0)
    return found

def _matches_exact(element, exact: dict) -> bool:
    if 'name' in exact and (element.name or '') != exact['name']:
        return False
    if 'class_name' in exact and (element.class_name or '') != exact['class_name']:
        return False
    if 'automation_id' in exact and (element.automation_id or '') != exact['automation_id']:
        return False
    if 'control_type' in exact and element.control_type != exact['control_type']:
        return False
    return True

# ------------------------------------------------- 一次往返 + 父链校验（快路）

def _is_desktop_root(element) -> bool:
    """是不是桌面根。桌面根上做 Descendants 等于把整个桌面翻一遍。"""
    try:
        return element.parent() is None
    except Exception:                                     # noqa: BLE001
        return False

def _depth_from(element, parent, limit: int):
    """``element`` 到 ``parent`` 的边数；超窗或走不到 ``parent`` 返回 None。

    父链用的是 :meth:`Element.parent`（raw walker），建树、重认、复核三处同
    一个视图，层数才对得上。每步一次跨进程调用（实测 0.07~0.36 ms），所以
    上限先卡死：一旦步数超窗立刻判否，不为一棵深树的边角把祖先链走到底。
    """
    try:
        parent_rid = parent.runtime_id
    except Exception:                                     # noqa: BLE001
        return None
    depth = 0
    current = element
    while depth < limit:
        try:
            above = current.parent()
        except Exception:                                 # noqa: BLE001
            return None
        depth += 1
        if above is None:
            return None
        try:
            if above.runtime_id == parent_rid:
                return depth
        except Exception:                                 # noqa: BLE001
            return None
        current = above
    return None

def _probe_candidates(parent, level: Level):
    """一次 ``FindAll(Descendants, 条件)`` + 父链深度校验，返回窗口内的候选。

    三种返回各有含义：

    * ``None`` —— 这条路不适用（没有可下推的条件 / 是桌面根 / 候选太多），
      调用方退回逐层展开；
    * ``[]`` —— 控件视图**确实**一条都没有（provider 报错会被吞成 None），
      调用方直接走 raw 视图兜底，省掉一遍控件视图全扫；
    * 非空列表 —— 窗口内的候选，**顺序是 provider 的、不是树先序**，所以只有
      恰好一个时才能采纳（见模块文档里那条实测）。
    """
    if level.depth <= 1:
        return None
    if _is_desktop_root(parent):
        return None
    exact = level.exact()
    if not exact:
        return None
    try:
        hits = parent.find_all(scope=SCOPE_DESCENDANTS, cached=False, **exact)
    except Exception:                                     # noqa: BLE001
        return None
    if len(hits) > PROBE_MAX_HITS:
        return None
    kept = []
    for hit in hits:
        if not _matches_exact(hit, exact):
            continue
        if _depth_from(hit, parent, level.depth) is None:
            continue
        if not level.matches(hit):
            continue
        kept.append(hit)
    return kept

def _raw_fallback(parent, level: Level, deadline: float | None, *, collect_all: bool):
    """raw 视图兜底扫一遍（建树就是 raw，非控件壳层下的控件只在这里可见）。"""
    limit = deadline
    if limit is None:
        limit = time.monotonic() + RAW_FALLBACK_BUDGET
    return _scan(parent, level, limit, raw=True, collect_all=collect_all)

def find_all(parent, level: Level) -> list:
    """在 ``parent`` 的子树里找这一层的全部命中（按树序）。

    ``Depth`` 有值时先试「一次 Descendants + 父链校验」（唯一命中才采纳，
    见 :func:`_probe_candidates`）；不成立再退回 ``_bounded_search`` 逐层展开，
    口径与命中顺序完全按老路，不会因为快路而改变结果。

    ``Depth`` 缺省（无限深）时先走一次 ``FindAll(Descendants)``（控件视图，
    一次带回整批，最快），**一条都没有再按 raw 视图扫一遍** —— 建树走的是
    raw，落在非控件壳层下面的控件在 ``FindAll`` 里根本不存在，不回退就等于
    「控件明明在树里，验证说 0 条」。
    """
    if level.depth:
        kept = _probe_candidates(parent, level)
        if kept is None:
            diag.record('locator.probe_fallback')      # 探候选不适用，退逐层
        else:
            if len(kept) == 1 and max(1, level.found_index) == 1:
                return kept
            if not kept:
                return _raw_fallback(parent, level, None, collect_all=True)
        return _bounded_search(parent, level, None, collect_all=True)
    exact = level.exact()
    found = parent.find_all(cached=True, **exact)
    if level.needs_filter:
        found = [el for el in found if level.matches(el)]
    if found:
        return found
    return _raw_fallback(parent, level, None, collect_all=True)

def level_of(*, control_type=None, name=None, class_name=None,
             automation_id=None, sub_name=None, regex_name=None,
             found_index=1, depth=0) -> Level:
    """把一组**关键字条件**建成 :class:`Level`（:func:`find_one` 的便捷入口用）。

    与 :func:`parse` 同一套校验：控件类型可给整数 id 或名字（``'Button'``）；
    ``regex_name`` 给字符串时按 ``re.IGNORECASE`` 编译；``found_index`` 从 1 数，
    负数从末尾数；``depth=1`` 只看直接子级，0 表示不限。
    """
    if name is not None and not isinstance(name, str):
        raise LocatorError('name 必须是字符串')
    if sub_name is not None and not isinstance(sub_name, str):
        raise LocatorError('sub_name 必须是字符串')
    if regex_name is not None:
        if isinstance(regex_name, str):
            try:
                regex_name = re.compile(regex_name, re.IGNORECASE)
            except re.error as exc:
                raise LocatorError(f'regex_name 不是合法正则：{exc}') from None
        elif not hasattr(regex_name, 'search'):
            raise LocatorError('regex_name 必须是字符串或已编译的正则')
    if isinstance(depth, bool) or not isinstance(depth, int) or depth < 0:
        raise LocatorError('depth 必须是非负整数')
    type_id = None
    if control_type is not None:
        # 是的，``_as_type_id`` 现在自己就会对未知名字抛。这里不再判一次：
        # 两处判零的结果是「修了一处、忘了另一处」——0.2.24 就栽在这，只补了
        # ``level_of``，``parse`` 那条路照样静默返回 ``Level(type=0)``。
        type_id = _as_type_id(control_type)
    return Level(
        control_type=type_id,
        name=name,
        class_name=class_name,
        automation_id=automation_id,
        sub_name=sub_name,
        regex_name=regex_name,
        found_index=_as_index(found_index),
        depth=depth,
    )

def find_one(parent, level: Level | None = None, **conditions):
    """``foundIndex`` 那一个；拿不到返回 ``None``。

    ``level`` 不给时可以**直接给关键字条件**建一层（0.2.24 起）。这是老包
    ``SearchControl(searchFromControl=..., SubName=..., RegexName=..., foundIndex=...)``
    的对应物::

        locator.find_one(win, name='保存', control_type='Button', found_index=2)
        locator.find_one(win, sub_name='确定', depth=1)
        locator.find_one(win, regex_name=r'^确定$', found_index=-1)

    只要取第一个命中，按深度选最快且语义正确的路径：

    * 无限深 → ``FindFirst(Descendants)``；
    * ``Depth == 1`` → ``FindFirst(Children)``（桌面根上 9.7 ms，而
      ``FindAll(Children)`` 要 870 ms，这是旧实现的大头）；
    * ``Depth > 1`` → 先 raw 先序 DFS 早停：与建树同视图、同树序，在短预算
      ``RAW_FAST_BUDGET`` 内命中即返回（任务管理器深层 HeaderItem 实测约
      30-35 ms，而 ``FindAll(Descendants)`` 约 600-700 ms）。超时或未命中
      再走 ``_probe_candidates``（一次 Descendants + 父链校验），仍无结果
      才 ``_bounded_search`` / raw 兜底。

    给了 ``sub_name`` / ``regex_name`` 或 ``found_index != 1`` 时无法早停，
    直接 ``find_all`` 整批拉回再本地筛/取第 N 个。

    **``FindFirst`` / ``FindAll`` 的视图都是控件视图，miss 不等于不存在**，
    所以各条路落空时都按 raw 视图补扫一遍再判红 —— 否则落在非控件壳层下面
    的目标会被误报「没找到」。
    """
    if level is None:
        level = level_of(**conditions)
    elif conditions:
        raise LocatorError('给了 level 就不要再给条件关键字')
    if level.needs_filter or level.found_index not in (0, 1):
        return _pick(find_all(parent, level), level.found_index)
    if level.depth == 1:
        # 只发一次 FindFirst(Children)。0.8.0 试过在前面插一条 raw walker 早停
        # （`_walker_first`），实测并不更快：Win32 静态窗 3 个子级下 walker 三跳
        # 合计 0.83 ms，provider 的单次 FindFirst 0.82~1.48 ms 随机器忙率浮动，
        # 两者在噪声内。而插进去会多一次 raw_children（1.54 ms/层），大窗口上是
        # 纯亏 —— 所以撤销，这一层保持「一次条件搜索」。
        hit = parent.find_first(scope=SCOPE_CHILDREN, cached=False, **level.exact())
        if hit is not None:
            return hit
        return _pick(_raw_fallback(parent, level, None, collect_all=False), 1)
    if level.depth:
        # foundIndex 已在上方限定为 0/1（取第一个）。先试 raw 先序 DFS 早停：
        # 建树的 Depth/foundIndex 按 raw 视图计算，目标靠前时只展开沿途父节点
        # （任务管理器深层 HeaderItem 实测约 35ms），而 provider 的
        # FindAll(Descendants) 即使只命中一个也要全树扫描（同场景约 630ms）。
        # 短预算内命中即返回；超时/未命中再走 probe + raw 兜底，结果不变。
        quick = _scan(parent, level, time.monotonic() + RAW_FAST_BUDGET, raw=True)
        if quick:
            return _pick(quick, level.found_index)
        kept = _probe_candidates(parent, level)
        if kept is None:
            diag.record('locator.probe_fallback')      # 探候选不适用，退逐层
        else:
            if len(kept) == 1:
                return kept[0]
            if not kept:
                return _pick(_raw_fallback(parent, level, None,
                                           collect_all=False), 1)
        return _pick(_bounded_search(parent, level, None), 1)
    hit = parent.find_first(cached=False, **level.exact())
    if hit is not None:
        return hit
    return _pick(_raw_fallback(parent, level, None, collect_all=False), 1)

# ------------------------------------------------------ 失败归因：逐层断点
#
# 复核失败时用户要回答的是「**哪一层**断了、为什么断」，只回一句「没找到这个
# 控件」等于让他自己去数链上有几层。这一节把断点证据取齐，文案在
# :mod:`gcs.verify_probe` 里拼（locator 不碰 i18n）。

#: 这层在父级窗口内确实**一个都没有**。
DIAG_MISSING = 'missing'

#: 控件在，但**实际层级**和链里写的 ``Depth`` 对不上（链过期是最常见的死法）。
DIAG_DEPTH = 'depth'

#: 窗内明明有候选，还是拿不到 —— 只可能是 ``foundIndex`` 越界。
DIAG_INDEX = 'index'

#: 父级是桌面根 / provider 出错：判不了，不猜。
DIAG_GAVE_UP = 'gave_up'

#: 找实际深度时的父链上限。链层级再深也不会超过这个数，卡死避免走到底。
DIAG_DEPTH_CAP = 96

class LayerDiag:
    """一条链上**某一层**的断点证据。

    ``count`` / ``wider`` / ``depth_seen`` 是 ``None`` 表示「这一项没测」（桌面根、
    provider 报错、或者这层本来就过了），不是 0。

    「raw 视图里有没有」**不在这里**：复核那趟本来就会在控件视图没命中时补扫
    raw（:func:`find_one` 的兜底），所以走到断点这一层时 raw 已经问过了 —— 再扫
    一遍只是把失败耗时翻倍（实测 385 → 723 ms），一点新信息都没有。
    """

    __slots__ = ('index', 'total', 'level', 'ok', 'count', 'wider',
                 'depth_seen', 'hint', 'error')

    def __init__(self, index, total, level, ok, count=None, wider=None,
                 depth_seen=None, hint='', error=''):
        self.index = index
        self.total = total
        self.level = level
        self.ok = ok
        self.count = count
        self.wider = wider
        self.depth_seen = depth_seen
        self.hint = hint
        self.error = error

    @property
    def number(self) -> int:
        """1 起的层号（``index`` 是 0 起的下标）。"""
        return self.index + 1

    def __repr__(self):
        return (f'LayerDiag(#{self.number}/{self.total}, ok={self.ok}, '
                f'hint={self.hint!r}, count={self.count}, wider={self.wider}, '
                f'depth={self.depth_seen})')

def _layer_evidence(parent, level: Level, index: int, total: int) -> LayerDiag:
    """一层没命中时，把它「有几个候选 / 差在哪」量出来。

    只发一次 ``Descendants``（``Depth == 1`` 且子级空时再加一次，用来回答
    「它是不是被包深了一层」）。raw 视图不在这里扫：复核那趟已经补扫过了
    （见 :class:`LayerDiag` 的说明），再扫只是把失败耗时翻倍。
    """
    count = wider = depth_seen = None
    hint = error = ''
    if _is_desktop_root(parent):
        return LayerDiag(index, total, level, False, hint=DIAG_GAVE_UP,
                         error='父级是桌面根，不枚举整个桌面')
    exact = level.exact()
    scope = SCOPE_CHILDREN if level.depth == 1 else SCOPE_DESCENDANTS
    hits = None
    try:
        hits = parent.find_all(scope=scope, cached=False, **exact)
    except Exception as exc:                              # noqa: BLE001
        hint, error = DIAG_GAVE_UP, str(exc)
    if hits is not None:
        hits = [hit for hit in hits
                if _matches_exact(hit, exact) and level.matches(hit)]
        wider = len(hits)
        if level.depth <= 1:
            count = wider
            if not wider:
                # ``Depth == 1`` 刚只看了直接子级。控件被包了一层（页面改版最
                # 常见）时，这一层就是「明明在、偏说没有」—— 再问一次
                # Descendants，只为了报出「它现在在第几层」。
                try:
                    deeper = parent.find_all(scope=SCOPE_DESCENDANTS,
                                             cached=False, **exact)
                except Exception:                         # noqa: BLE001
                    deeper = []
                deeper = [hit for hit in deeper
                          if _matches_exact(hit, exact) and level.matches(hit)]
                if deeper:
                    wider = len(deeper)
                    seen = [_depth_from(hit, parent, DIAG_DEPTH_CAP)
                            for hit in deeper[:4]]
                    seen = [depth for depth in seen if depth]
                    depth_seen = min(seen) if seen else None
        else:
            count = sum(1 for hit in hits
                        if _depth_from(hit, parent, level.depth) is not None)
            if wider and not count:
                seen = [_depth_from(hit, parent, DIAG_DEPTH_CAP)
                        for hit in hits[:4]]
                seen = [depth for depth in seen if depth]
                depth_seen = min(seen) if seen else None
    if not hint:
        if count:
            hint = DIAG_INDEX
        elif depth_seen:
            hint = DIAG_DEPTH
        else:
            hint = DIAG_MISSING
    return LayerDiag(index, total, level, False, count=count, wider=wider,
                     depth_seen=depth_seen, hint=hint, error=error)

def diagnose(plan, *, elements=(), root=None, timeout: float | None = None):
    """逐层走一遍，把**第一次断掉的那一层**的证据带回来。

    只在复核失败时调用。``elements`` 传 :class:`WalkResult.elements`（已经解出
    的那几层）：那样就**不必重搜一遍**，直接对断点那层取证 —— 重搜是纯浪费，
    而且 ``foundIndex`` 越界这类失败本身就要走最慢的逐层展开，重搜一次能把
    500 ms 叠出来（实测 D 链 533 ms → 90 ms）。

    不传 ``elements`` 就自己走（单测和离线排查用），走到第一次断掉为止：
    后面的层还没轮到，猜它断没断没有意义。

    返回 ``LayerDiag`` 元组；全过（比如控件刚好又回来了）时每层都是
    ``ok=True``，界面据此说「这次又找到了」而不是硬报红。
    """
    try:
        levels = parse(plan)
    except LocatorError:
        return ()
    total = len(levels)
    done = list(elements or ())
    rows = [LayerDiag(index, total, level, True)
            for index, level in enumerate(levels[:len(done)])]
    parent = done[-1] if done else root
    for index in range(len(done), total):
        level = levels[index]
        if parent is None:
            parent = _root_element()
            if parent is None:
                rows.append(LayerDiag(index, total, level, False,
                                      hint=DIAG_GAVE_UP, error='拿不到桌面根'))
                return tuple(rows)
        if done:
            # 父级已知：这层就是复核时断掉的那层，直接取证，不再重搜。
            rows.append(_layer_evidence(parent, level, index, total))
            return tuple(rows)
        try:
            hit = find_one(parent, level)
        except Exception as exc:                          # noqa: BLE001
            rows.append(LayerDiag(index, total, level, False,
                                  hint=DIAG_GAVE_UP, error=str(exc)))
            return tuple(rows)
        if hit is None:
            rows.append(_layer_evidence(parent, level, index, total))
            return tuple(rows)
        rows.append(LayerDiag(index, total, level, True))
        parent = hit
    return tuple(rows)

# ---------------------------------------------------------------------- 走链

class WalkResult:
    """一次走链的结果。``reason`` 只在失败时有效（MISS / BAD_PLAN / ERROR /
    BUDGET）。"""

    __slots__ = ('ok', 'elements', 'reason', 'failed_level', 'error', 'elapsed')

    def __init__(self, ok, elements=(), reason='', failed_level=-1,
                 error='', elapsed=0.0):
        self.ok = ok
        self.elements = elements
        self.reason = reason
        self.failed_level = failed_level
        self.error = error
        self.elapsed = elapsed

    @property
    def hit(self):
        return self.elements[-1] if self.elements else None

    def stage(self, split: int) -> str:
        """按切点归因：失败发生在锚段还是尾段。"""
        if not split or self.failed_level < 0:
            return ''
        return 'anchor' if self.failed_level < split else 'tail'

    def __repr__(self):
        return (f'WalkResult(ok={self.ok}, levels={len(self.elements)}, '
                f'reason={self.reason!r}, failed={self.failed_level}, '
                f'{self.elapsed * 1000:.0f}ms)')

def walk(plan, *, root=None, timeout: float | None = None,
         stop_at: int = 0) -> WalkResult:
    """按计划逐层搜索，返回走过的每一层命中的元素（含根层）。

    ``root`` 缺省时用线程内的桌面根；``stop_at`` 是只走到第 N 层（用于
    「先单独确认锚点」的归因）。
    """
    started = time.monotonic()
    deadline = None if timeout is None else started + max(0.0, timeout)
    try:
        levels = parse(plan)
    except LocatorError as exc:
        return WalkResult(False, reason=BAD_PLAN, error=str(exc),
                          elapsed=time.monotonic() - started)
    elements = []
    parent = root
    for index, level in enumerate(levels):
        if stop_at and index >= stop_at:
            break
        try:
            if parent is None:
                parent = _root_element()
                if parent is None:
                    return WalkResult(False, tuple(elements), MISS, index,
                                      '拿不到桌面根', time.monotonic() - started)
            element = find_one(parent, level)
        except LocatorError as exc:
            return WalkResult(False, tuple(elements), BAD_PLAN, index, str(exc),
                              time.monotonic() - started)
        except Exception as exc:                  # noqa: BLE001  provider 出错
            return WalkResult(False, tuple(elements), ERROR, index, str(exc),
                              time.monotonic() - started)
        if element is None:
            return WalkResult(False, tuple(elements), MISS, index, '',
                              time.monotonic() - started)
        elements.append(element)
        parent = element
        if deadline is not None and time.monotonic() > deadline:
            # 预算用完：这一层是命中了，但**链尾还没验到**。以前这里 break
            # 后仍返回 ok=True，调用方拿 elements[-1] 当「命中的控件」判级
            # ——半路的 Pane 被说成「点到的不是它」，用户看到的红按钮其实
            # 是「没验完」。结果码分开走，由调用方决定怎么讲。
            return WalkResult(False, tuple(elements), BUDGET, len(elements), '',
                              time.monotonic() - started)
    return WalkResult(True, tuple(elements), elapsed=time.monotonic() - started)

def _root_element():
    """桌面根：优先用调用方线程已绑定的 Runtime，避免另开 STA 线程。"""
    from . import quick
    return quick.root_element()
