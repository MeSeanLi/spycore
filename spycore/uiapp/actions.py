"""在 :class:`~spycore.uiapp.element.Element` 上执行「动作」。

动作表（``gcs.detail.ACTIONS``）是按老包的控件 API 写的：``Click``、
``GetParentControl``、``Invoke``…… 本层负责把它落到新对象模型上，规则有两条：

1. **能用模式就不用坐标**。``Click`` 先试 ``InvokePattern.Invoke``，再试
   ``LegacyIAccessiblePattern.DoDefaultAction``，都不行才退回矩形中心点击。
   坐标点击会真的移动光标，是最后手段，不是默认手段。
2. **拿不到能力就明说**。模式取不到、矩形为空、按键名不认识 —— 一律抛
   :class:`ActionUnsupported`，由界面层显示成「这个控件不支持 X」。不静默返回
   ``None``：那会变成「点了但没反应」，正是本项目最忌讳的失效形态。

动作对象只按鸭子类型取属性（``pattern`` / ``member`` / ``name`` / ``args``），
本模块不 import ``gcs``，避免包之间成环。
"""
from __future__ import annotations

from collections import namedtuple
import warnings

from . import diag
from . import input as _input
from .patterns import PATTERN_IDS




__all__ = [
    'Action',
    'ActionUnsupported',
    'action',
    'apply',
    'can_apply',
    'click',
    'close_window',
    'collapse',
    'expand',
    'expand_state',
    'get_value',
    'is_selected',
    'select',
    'set_value',
    'toggle',
    'toggle_state',
    'VERIFY_MODES',
]

class ActionUnsupported(RuntimeError):
    """这个元素做不了这个动作（能力边界，不是程序错误）。"""


# ------------------------------------------------------------------ 基础工具


def _rect(element):
    rect = element.rect
    if rect is None:
        raise ActionUnsupported('控件没有矩形（可能已消失或在屏幕外）')
    return tuple(rect)


def _focus(element) -> None:
    """把焦点给元素。拿 SetFocus 失败不当错误 —— 部分 provider 不实现它。"""
    try:
        element.raw.SetFocus()
    except Exception:                      # noqa: BLE001
        pass


def _pattern(element, name):
    pid = PATTERN_IDS.get(name)
    if pid is None:
        raise ActionUnsupported(f'未知模式 {name}')
    pattern = element.pattern(pid)
    if pattern is None:
        raise ActionUnsupported(f'控件不支持 {name} 模式')
    return pattern


def _member(target, dotted: str):
    """按 ``DocumentRange.GetText`` 这种点分名字逐段取。"""
    current = target
    for part in dotted.split('.'):
        current = getattr(current, part)
    return current


def _call(target, dotted: str, args):
    member = _member(target, dotted)
    return member(*args) if callable(member) else member


# ------------------------------------------------------------------ 鼠标类动作


#: 已就「非 point 路径忽略 human/hold」提醒过的 runtime（每 runtime 一次）。
_HUMAN_IGNORED_WARNED = set()


def _warn_human_ignored(element, path: str) -> None:
    """``human``/``hold`` 只对坐标回退有意义，走模式路径时要说一声。

    以前这两条是被**静默忽略**的：调用方传了 ``human=True``、拿到返回值
    ``'Invoke'``，以为点带拟人轨迹，实际一次鼠标都没动（第三方复核
    2026-12-26 建议-6 抓到的）。返回值里虽有路径名，但要翻文档才知道意味着
    「参数没生效」，所以这里给一条 ``RuntimeWarning``，每个 runtime 只报一次，
    免得批量点击刷屏。
    """
    rt = getattr(element, '_runtime', None)
    key = id(rt)
    if key in _HUMAN_IGNORED_WARNED:
        return
    _HUMAN_IGNORED_WARNED.add(key)
    warnings.warn(
        f'actions.click 走了 {path} 模式路径：human/hold 只对坐标回退有意义，'
        f'本次传的拟人轨迹与按住时长没有生效（要真走鼠标请用 input.click）',
        RuntimeWarning, stacklevel=3)


#: 三档校验强度（1.1.0）。零等待是默认，**校验要显式买**：
#:
#: - ``'none'``：不校验，也不探活。语义与 1.0.0 完全一致，最快；
#: - ``'alive'``：动作前一次 ``IsWindow``（本机调用，0.8 µs），动作后不复核；
#: - ``'identity'``：动作前取一次 ``RuntimeId`` 指纹，动作后再现读一次比对。
#:
#: 为什么 ``'identity'`` 必须比 RuntimeId 而不是只比 ``IsWindow``：1.0.0 的
#: ``hwnd_gone`` 只判「原生窗口还在不在」，窗口在、控件被 provider 重建
#: （Chromium 换节点、WinForms 重排）它一律放行。只比句柄的第三档等于第二档，
#: 白加一层。邻线 GCS 侧 2026-12-28 的回执也是这个口径。
VERIFY_MODES = ('none', 'alive', 'identity')


def _norm_verify(verify) -> str:
    if verify is None:
        return 'none'
    if not isinstance(verify, str):
        raise ActionUnsupported(f'verify 只认 none/alive/identity，收到 {verify!r}')
    mode = verify.strip().lower()
    if mode not in VERIFY_MODES:
        raise ActionUnsupported(
            f'verify 只认 none/alive/identity，收到 {verify!r}')
    return mode


def _live_runtime_id(element) -> tuple:
    """现问一次 ``RuntimeId``（跨进程一次往返，约 0.1 ms）。"""
    from .props import PROPERTY_IDS, live_value
    try:
        got = live_value(element.raw, PROPERTY_IDS['runtime_id'])
    except Exception as exc:              # noqa: BLE001
        from .errors import classify
        raise classify(exc, op='action', detail='verify.runtime_id') from exc
    return tuple(got or ())


def _alive_or_stale(element, op: str) -> None:
    from .element import hwnd_gone
    from .errors import UiaStale
    if hwnd_gone(element):
        raise UiaStale('元素已不可达（原生窗口/控件已销毁，进程仍在）', op=op)


def _verify_before(element, mode: str):
    """动作前的准备：``alive`` 探一次句柄，``identity`` 再取一份 RuntimeId。"""
    if mode == 'none':
        return None
    _alive_or_stale(element, 'action')
    if mode != 'identity':
        return None
    from .props import PROPERTY_IDS
    rid = None
    cache = getattr(element, '_cache', None)
    if isinstance(cache, dict):
        # 缓存树上的元素本地就带着 RuntimeId：动作前那份指纹是白拿的，
        # 于是 identity 档只付**一次**现读（动作后）。RuntimeId 在元素存续期内
        # 不变，所以拿缓存值当「动作前」完全等价。
        rid = cache.get(PROPERTY_IDS['runtime_id'])
    if rid is None:
        rid = _live_runtime_id(element)
    if not rid:
        # 拿不到 RuntimeId 的 provider 是存在的（少数代理会给空序）。这时没有
        # 身份判据 —— 明确降级成存活校验并留痕，不装作「验过了」。
        diag.record('action.verify_no_id')
    return rid


def _verify_after(element, mode: str, before, op: str = 'action') -> None:
    """动作后的复核：先探活，``identity`` 再比 RuntimeId。

    重建与失效都抛 :class:`UiaStale`，让上层分支到「重定位」而不是「重试同一个
    指针」。比对上但 ``before`` 为空（无判据）时只做事后探活，日志里已有
    ``action.verify_no_id`` 那条痕迹。
    """
    if mode == 'none':
        return
    from .errors import UiaStale
    _alive_or_stale(element, op)
    if mode != 'identity' or not before:
        return
    after = _live_runtime_id(element)
    if after != tuple(before):
        raise UiaStale('控件在动作过程中被重建（RuntimeId 变了）', op=op)


def _click(element, *, button='left', count=1, human=None, hold=0.0,
           verify='none', before=None):
    """先试模式，再退回坐标点击；返回用掉的路径名，便于日志与排查。"""
    wants_human = bool(human) or hold > 0
    if count == 1 and button == 'left':
        for pattern_name, member in (('Invoke', 'Invoke'),
                                     ('LegacyIAccessible', 'DoDefaultAction')):
            pattern = element.pattern(PATTERN_IDS[pattern_name])
            if pattern is None:
                continue
            try:
                _call(pattern, member, ())
            except Exception:              # noqa: BLE001  模式存在但拒绝执行
                diag.record('action.pattern_refused')
                # 模式报错有两种可能：provider 就是不支持，或者元素在这一瞬间
                # 被重建/销毁（这时旧指针自然调不动）。买了校验就必须先分清，
                # 否则「失效」会被当成「不支持」，下一步坐标回退会点到别处。
                _verify_after(element, verify, before, 'action')
                continue
            if wants_human:
                _warn_human_ignored(element, pattern_name)
            return pattern_name
    kwargs = {'button': button, 'count': count}
    if human is not None:
        kwargs['human'] = human
    if hold:
        kwargs['hold'] = hold
    _input.click_center(_rect(element), **kwargs)
    diag.record('action.point_fallback')
    return 'point'


def click(element, *, button='left', count=1, human=None, hold=0.0, verify='none'):
    """点一下元素：能用模式就用模式，不行才退坐标点击。返回用掉的路径名。

    ``human`` 传 ``True`` 走拟人轨迹（见 :mod:`spycore.uiapp.input` 的
    ``human_like`` 开关），``hold`` 是坐标点击时按下→抬起的间隔（秒）。
    两个参数只对**坐标回退**这条路有意义：走 Invoke/DoDefaultAction 时不碰
    鼠标，自然不会有人手轨迹。

    ``verify``（1.1.0）三档校验强度，默认 ``'none'``（零等待语义不变）：

    - ``'none'``：动作前不探活、动作后不复核，与 1.0.0 完全一致；
    - ``'alive'``：动作前探一次 ``IsWindow``（约 0.8 µs），动作后不复核；
    - ``'identity'``：动作前后各读一次 ``RuntimeId`` 比对（每次约 0.1 ms）。
      窗口还在但控件被 provider 重建（Chromium 换节点、WinForms 重排）也能
      当场发现 —— 只比句柄做不到这件事。

    买了校验的档位在发现失效/重建时抛 :class:`UiaStale`（不是
    ``ActionUnsupported``）：上层据此重定位，而不是重试同一个指针。
    拿不到 RuntimeId 的 provider 会由 ``'identity'`` 降级为存活校验，并在
    :mod:`spycore.uiapp.diag` 留一条 ``action.verify_no_id``（降级看得见）。
    """
    mode = _norm_verify(verify)
    before = _verify_before(element, mode)
    path = _click(element, button=button, count=count, human=human, hold=hold,
                  verify=mode, before=before)
    _verify_after(element, mode, before, 'action')
    return path


def _sibling(element, step):
    """兄弟节点：靠父级子序列定位自己，再前后挪一格。

    先比对象本身（同一次枚举里拿到的就是它），再退回 RuntimeId —— provider
    偶尔给空 RuntimeId，只认 rid 会把「同一个控件」认成不同。
    """
    parent = element.parent()
    if parent is None:
        return None
    kids = parent.children()
    own = tuple(element.runtime_id or ())
    index_self = -1
    for index, kid in enumerate(kids):
        if kid is element:
            index_self = index
            break
    if index_self < 0 and own:
        for index, kid in enumerate(kids):
            if tuple(kid.runtime_id or ()) == own:
                index_self = index
                break
    if index_self < 0:
        raise ActionUnsupported('在父级里找不到自己，兄弟不可定位')
    target = index_self + step
    return kids[target] if 0 <= target < len(kids) else None


def _property(element, pid):
    from .props import live_value
    return live_value(element.raw, int(pid))


# ------------------------------------------------------------------ 动作对象

#: 动作对象只按鸭子类型取这四个属性，宿主应用（gcs 的 ``detail.ACTIONS``）
#: 用自己的类也能直接进来；``spycore`` 这边给一个等价的最小实现，省得
#: 外部用户为了 ``apply`` 一句还得自己造类。
Action = namedtuple('Action', ('name', 'pattern', 'member', 'args'), defaults=(None, None, ()))


def action(name: str, pattern: str | None = None, member: str | None = None,
           args: tuple = ()) -> Action:
    """造一个动作对象。``pattern``/``member`` 为空时按元素级动作分派。"""
    return Action(name, pattern, member, tuple(args))


INVOKE = Action('Invoke', 'Invoke', 'Invoke')
CLICK = Action('Click')
DOUBLE_CLICK = Action('DoubleClick')
RIGHT_CLICK = Action('RightClick')
SET_FOCUS = Action('SetFocus')
EXISTS = Action('Exists')
EXPAND = Action('Expand', 'ExpandCollapse', 'Expand')
COLLAPSE = Action('Collapse', 'ExpandCollapse', 'Collapse')
TOGGLE = Action('Toggle', 'Toggle', 'Toggle')
SELECT = Action('Select', 'SelectionItem', 'Select')
SET_VALUE = Action('SetValue', 'Value', 'SetValue')

# ------------------------------------------------------------------ 动作分派

#: 点击类的三种变体。``apply`` 统一走 :func:`click`，于是 ``verify`` 只有一个
#: 出处（不给就零等待，与 1.0.0 一致）。
_CLICK_KINDS = {
    'Click': {},
    'DoubleClick': {'count': 2},
    'RightClick': {'button': 'right'},
}

_ELEMENT_ACTIONS = {
    'SetFocus': lambda el, args: el.raw.SetFocus(),
    'SendKey': lambda el, args: (_focus(el), _input.send_keys(str(args[0])))[-1],
    'SendKeys': lambda el, args: (_focus(el), _input.send_keys(str(args[0])))[-1],
    'Exists': lambda el, args: True,
    'GetClickablePoint': lambda el, args: (
        (_rect(el)[0] + _rect(el)[2]) // 2, (_rect(el)[1] + _rect(el)[3]) // 2),
    'GetParentControl': lambda el, args: el.parent(),
    'GetFirstChildControl': lambda el, args: el.first_child(),
    'GetLastChildControl': lambda el, args: (el.children() or [None])[-1],
    'GetNextSiblingControl': lambda el, args: _sibling(el, 1),
    'GetPreviousSiblingControl': lambda el, args: _sibling(el, -1),
    'GetChildren': lambda el, args: el.children(),
    'GetPropertyValue': lambda el, args: _property(el, args[0]),
    'GetPattern': lambda el, args: el.pattern(int(args[0])),
}


def apply(element, action, args=(), *, verify='none'):
    """执行一个动作；不认识/做不到都抛 :class:`ActionUnsupported`。

    ``verify`` 只对点击类（``Click`` / ``DoubleClick`` / ``RightClick``）有意义，
    语义与 :func:`click` 的 ``verify`` 完全一致（默认 ``'none'``）。
    """
    if element is None:
        raise ActionUnsupported('没有控件可执行动作')
    spec = _CLICK_KINDS.get(action.name)
    if spec is not None:
        return click(element, verify=verify, **spec)
    handler = _ELEMENT_ACTIONS.get(action.name)
    if handler is not None:
        return handler(element, tuple(args))
    if action.pattern is not None:
        pattern = _pattern(element, action.pattern)
        return _call(pattern, action.member or action.name, tuple(args))
    raise ActionUnsupported(f'未实现的动作 {action.name}')


_PROBE_ONLY = frozenset({'GetPattern'})


# ------------------------------------------------------- 给包外用户的成品动作
#
# 上面那套 ``apply(element, action)`` 要一个「动作对象」，那是给产品侧的声明表
# 用的（``gcs.detail.ACTIONS``）。包外用户手里只有 Element，按其用法再补五个
# 不成对的成品动作：能做就做，做不到抛 ActionUnsupported（不静默返回 None）。


def _do(element, pattern_name, member, args=(), *, dotted=None):
    pattern = _pattern(element, pattern_name)
    try:
        return _call(pattern, dotted or member, args)
    except ActionUnsupported:
        raise
    except Exception as exc:                # noqa: BLE001
        from .errors import classify
        raise classify(exc, op='action', detail=f'{pattern_name}.{member}') from exc


def select(element):
    """选中项（列表项 / 选项卡 / 树项）。走 ``SelectionItemPattern.Select``。"""
    return _do(element, 'SelectionItem', 'Select')


def is_selected(element) -> bool:
    """该项是否已选中；不支持 SelectionItem 时抛 ActionUnsupported。"""
    return bool(_do(element, 'SelectionItem', 'CurrentIsSelected',
                    dotted='CurrentIsSelected'))


def toggle(element):
    """切换（复选框 / 开关）。走 ``TogglePattern.Toggle``，返回切换后的状态。"""
    return _do(element, 'Toggle', 'Toggle')


def toggle_state(element):
    """当前切换状态（0 关 / 1 开 / 2 混合），走 ``TogglePattern.CurrentToggleState``。"""
    return _do(element, 'Toggle', 'CurrentToggleState', dotted='CurrentToggleState')


def expand(element):
    """展开（树项 / 下拉 / 折叠面板）。走 ``ExpandCollapsePattern.Expand``。"""
    return _do(element, 'ExpandCollapse', 'Expand')


def collapse(element):
    """收起，同上。"""
    return _do(element, 'ExpandCollapse', 'Collapse')


def expand_state(element) -> int:
    """展开状态（0 收起 / 1 展开 / 2 部分 / 3 叶子），``CurrentExpandCollapseState``。"""
    return _do(element, 'ExpandCollapse', 'CurrentExpandCollapseState',
               dotted='CurrentExpandCollapseState')


def set_value(element, text) -> None:
    """写入值（编辑框 / 组合框）。走 ``ValuePattern.SetValue``。

    只读控件会抛 ``UiaError``（provider 回 E_FAIL/E_NOTSUPPORTED），不要重试。
    """
    return _do(element, 'Value', 'SetValue', (str(text),))


def get_value(element) -> str:
    """读值。不支持 Value 时抛 ActionUnsupported，读不到抛 ``UiaError``。"""
    got = _do(element, 'Value', 'CurrentValue', dotted='CurrentValue')
    return '' if got is None else str(got)


def close_window(element) -> None:
    """关窗（走 ``WindowPattern.Close``）。没有该模式的不是窗口，抛 ActionUnsupported。"""
    return _do(element, 'Window', 'Close')


def can_apply(element, action) -> bool:
    """只问不动：这个元素支不支持这个动作（界面用来灰按钮）。"""
    if element is None:
        return False
    if action.name in _PROBE_ONLY:
        # GetPattern 是拿模式对象来探路的，拿不到就返回 None，不算"能执行"
        return False
    if action.name in _ELEMENT_ACTIONS or action.name in _CLICK_KINDS:
        return True
    if action.pattern is not None:
        pid = PATTERN_IDS.get(action.pattern)
        return False if pid is None else element.pattern(pid) is not None
    return False
