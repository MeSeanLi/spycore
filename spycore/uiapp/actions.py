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


def _click(element, *, button='left', count=1, human=None, hold=0.0):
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


def click(element, *, button='left', count=1, human=None, hold=0.0):
    """点一下元素：能用模式就用模式，不行才退坐标点击。返回用掉的路径名。

    ``human`` 传 ``True`` 走拟人轨迹（见 :mod:`spycore.uiapp.input` 的
    ``human_like`` 开关），``hold`` 是坐标点击时按下→抬起的间隔（秒）。
    两个参数只对**坐标回退**这条路有意义：走 Invoke/DoDefaultAction 时不碰
    鼠标，自然不会有人手轨迹。
    """
    return _click(element, button=button, count=count, human=human, hold=hold)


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

_ELEMENT_ACTIONS = {
    'Click': lambda el, args: _click(el),
    'DoubleClick': lambda el, args: _click(el, count=2),
    'RightClick': lambda el, args: _click(el, button='right'),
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


def apply(element, action, args=()):
    """执行一个动作；不认识/做不到都抛 :class:`ActionUnsupported`。"""
    if element is None:
        raise ActionUnsupported('没有控件可执行动作')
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
    if action.name in _ELEMENT_ACTIONS:
        return True
    if action.pattern is not None:
        pid = PATTERN_IDS.get(action.pattern)
        return False if pid is None else element.pattern(pid) is not None
    return False
