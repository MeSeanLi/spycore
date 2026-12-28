"""属性清单与取值口径。

首批 16 个属性一次冻结：改这份清单要走评审，因为它是缓存请求、基准和测试的共同前提。
取值口径（``normalize``）在这里统一，缓存路径与实时路径共用同一套归一化，
否则两条路径的对比会悄悄失真。
"""

from __future__ import annotations

#: 冻结的首批 16 属性：名称 -> UIA PropertyId。
#: 顺序即注意力顺序：前 6 个是拾取与展示最常用的。
PROPERTY_IDS: dict[str, int] = {
    'runtime_id': 30000,
    'rect': 30001,
    'process_id': 30002,
    'control_type': 30003,
    'localized_control_type': 30004,
    'name': 30005,
    'accelerator_key': 30006,
    'access_key': 30007,
    'has_focus': 30008,
    'is_keyboard_focusable': 30009,
    'is_enabled': 30010,
    'automation_id': 30011,
    'class_name': 30012,
    'help_text': 30013,
    'is_offscreen': 30022,
    'framework_id': 30024,
}

#: 建树真正要读的属性。子树缓存按这份清单装缓存：16 个属性里有一半
#: （access_key / accelerator_key / has_focus / help_text …）树上根本不用，
#: 让 provider 为每个节点多算 5 项纯属白花 —— 实测任务管理器 4829 节点的
#: 子树请求从 1234 ms 降到 1079 ms。清单外的属性仍能读，走按需实时取值。
#:
#: ``localized_control_type`` 也不在这份清单里：中文类型名在整棵树、界面、
#: 定位符文本、判级键上**一次都没用到**（``control_type_name`` 是从
#: ``control_type`` 的 ID 查表得来的），而它是单项最贵的缓存属性 ——
#: 资源监视器 5400 节点上单项 +1295 ms（8 项 6.1 s → 9 项 7.4 s）。
#: 需要时仍可 ``Element.localized_control_type`` 按需实时取，不进缓存请求。
TREE_PROPERTY_KEYS: tuple[str, ...] = (
    'runtime_id', 'rect', 'control_type',
    'name', 'automation_id', 'class_name', 'is_offscreen',
)
TREE_PROPERTY_IDS: dict[int, None] = {PROPERTY_IDS[k]: None for k in TREE_PROPERTY_KEYS}

#: 「只取身份」字段集（1.1.0）：整树采集只问这几项，其余属性走按需实时取值。
#:
#: 依据是邻线 GCS 侧的同机实测（2026-12-28）：瓶颈 100% 在 provider
#: **每节点每项的跨进程往返**，读回来之后本地消费只占 1.3%~3.8%
#: （427 节点：填充 3103 ms，读 6832 个属性 41 ms）。所以「少问」是线性收益：
#: 每节点 16 项 → 4 项，任务管理器同口径 1672 ms 降到约四分之一。
#:
#: ``runtime_id`` 是 ``GetRuntimeId()`` 方法而不是 ``Current*`` 属性，成本与
#: 一项属性同级；判级（``same`` / 失效复核）又要用它，所以默认带上。
#: 想更省可以显式传 ``fields=IDENTITY_FIELD_KEYS[1:]``。
#:
#: 注意这条**不进** ``TREE_PROPERTY_KEYS``：那份是建树默认口径，改它要走评审。
IDENTITY_FIELD_KEYS: tuple[str, ...] = (
    'runtime_id', 'name', 'class_name', 'control_type', 'rect',
)

#: UIA 枚举值（不依赖类型库常量也能构造请求，值自 UIAutomationCore 1.0 起未变）。
SCOPE_SUBTREE = 7
MODE_FULL = 1




__all__ = [
    'build_tree_cache_request',
    'control_type_id',
    'control_type_legacy_name',
    'control_type_name',
    'default_for',
    'live_value',
    'normalize',
    'rect_size',
    'CONTROL_TYPE_LEGACY_IDS',
    'CONTROL_TYPE_LEGACY_NAMES',
    'ELEMENT_VALUED_PIDS',
    'PROPERTY_IDS',
    'PROPERTY_NAME_PIDS',
    'IDENTITY_FIELD_KEYS',
]


def _field_pids(fields) -> list[int]:
    """属性名可迭代 → PropertyId 列表（保持给定顺序、去重）。

    名字不认识就抛 ``ValueError`` 并**点出是哪几个**：悄悄少取一项会让
    provider 少算一项，但调用方以为拿到了，读的时候才回空值 —— 那正是本项目
    反复踩的「静默失效」，宁可在构造请求时就炸。
    """
    if isinstance(fields, str):
        raise TypeError('fields 要一个属性名可迭代对象，不是单个字符串')
    out: list[int] = []
    unknown: list[str] = []
    for key in fields:
        pid = PROPERTY_IDS.get(str(key))
        if pid is None:
            unknown.append(str(key))
        elif pid not in out:
            out.append(pid)
    if unknown:
        raise ValueError('fields 里有不认识的属性名：' + '、'.join(unknown))
    if not out:
        raise ValueError('fields 不能为空')
    return out


def build_tree_cache_request(uia, *, raw_view: bool = False, extra_pids=(),
                             omit_pids=(), fields=None, scope=None):
    """整树缓存请求的**唯一**构造点。

    NewUIA（``Runtime.subtree_cache_request``）与 gcs（``read_cache``）原先各写
    一份：同样一次 ``TreeScope_Subtree`` + ``AutomationElementMode_Full``，
    只在 TreeFilter 与属性集上不同。两份实现最容易漏的是 ``Mode=Full``
    （默认是 Full，但显式 None 会得到「结构对、Current/Pattern 全报错」的
    只读元素），以及「属性集必须与身份判级的配对键一致」。收成一处之后，
    再改缓存契约只改这里。

    ``raw_view=True`` 取 ``RawViewCondition``（预定义的 raw 全集条件）；默认
    用 ``CreateTrueCondition()``，UIA 语义是「**不过滤**」，实际同样拿到 raw
    全集（含布局壳）——它**不是**控制视图。gcs 判级要看到布局壳层，所以那边
    显式走 ``raw_view=True``；这条差异只是条件对象不同，属性集与结果一致。

    ``extra_pids`` 留给调用方补自己必需的项（gcs 需要 ``IsControlElement``
    判「算不算控件」）。``omit_pids`` 用来**回退到旧口径**：某个调用点历史上
    不请求某项（如索引路历来只取 6 项身份、不取 rect），显式排除它，避免
    统一基底把 provider 的每节点成本悄悄抬高。

    ``fields``（1.1.0）：自定义要装进缓存的属性名（见
    :data:`IDENTITY_FIELD_KEYS`）。不传就走建树的 7 项默认口径。传了就**只**
    问这些项，其余属性照样能读，只是走按需实时取值。
    ``scope``（1.1.0）：默认 `TreeScope_Subtree`；只缓存命中元素本身时传
    ``1``（``TreeScope_Element``），与老 ``runtime.cache_request`` 同口径。
    """
    req = uia.CreateCacheRequest()
    req.TreeScope = SCOPE_SUBTREE if scope is None else int(scope)
    req.TreeFilter = uia.RawViewCondition if raw_view else uia.CreateTrueCondition()
    req.AutomationElementMode = MODE_FULL
    base = list(TREE_PROPERTY_IDS) if fields is None else _field_pids(fields)
    drop = {int(p) for p in omit_pids}
    for pid in dict.fromkeys(base + [int(p) for p in extra_pids]):
        if pid in drop:
            continue
        req.AddProperty(pid)
    return req

#: 不在首批 16 个之列、只按需现取的属性。
#: ``native_window_handle`` 只在需要 HWND（点解析、窗口归属）时读一次，
#: 放进缓存请求会让每个节点都多一次跨进程取值，得不偿失。
PID_NATIVE_WINDOW_HANDLE = 30020

#: ``IsControlElement``：判「这个元素算不算控件视图里的一个控件」。
#: 老库在 ``model`` 里用它把「布局壳」划出名册，同样只在按需判定时读一次。
PID_IS_CONTROL_ELEMENT = 30016

#: PropertyId -> 实时取值方式。``None`` 表示没有 ``Current*`` 属性，走专门的方法。
_LIVE_ATTR: dict[int, str | None] = {
    30000: None,                      # GetRuntimeId()
    30001: 'CurrentBoundingRectangle',
    30002: 'CurrentProcessId',
    30003: 'CurrentControlType',
    30004: 'CurrentLocalizedControlType',
    30005: 'CurrentName',
    30006: 'CurrentAcceleratorKey',
    30007: 'CurrentAccessKey',
    30008: 'CurrentHasKeyboardFocus',
    30009: 'CurrentIsKeyboardFocusable',
    30010: 'CurrentIsEnabled',
    30011: 'CurrentAutomationId',
    30012: 'CurrentClassName',
    30013: 'CurrentHelpText',
    30022: 'CurrentIsOffscreen',
    30024: 'CurrentFrameworkId',
    30020: 'CurrentNativeWindowHandle',
}

_STR_IDS = frozenset({30004, 30005, 30006, 30007, 30011, 30012, 30013, 30024})
_BOOL_IDS = frozenset({30008, 30009, 30010, 30022})

#: 标准控件类型名。只列常见项，未知类型返回 ``Custom``。
CONTROL_TYPE_NAMES: dict[int, str] = {
    50000: 'Button', 50001: 'Calendar', 50002: 'CheckBox', 50003: 'ComboBox',
    50004: 'Edit', 50005: 'Hyperlink', 50006: 'Image', 50007: 'ListItem',
    50008: 'List', 50009: 'Menu', 50010: 'MenuBar', 50011: 'MenuItem',
    50012: 'ProgressBar', 50013: 'RadioButton', 50014: 'ScrollBar',
    50015: 'Slider', 50016: 'Spinner', 50017: 'StatusBar', 50018: 'Tab',
    50019: 'TabItem', 50020: 'Text', 50021: 'ToolBar', 50022: 'ToolTip',
    50023: 'Tree', 50024: 'TreeItem', 50025: 'Custom', 50026: 'Group',
    50027: 'Thumb', 50028: 'DataGrid', 50029: 'DataItem', 50030: 'Document',
    50031: 'SplitButton', 50032: 'Window', 50033: 'Pane', 50034: 'Header',
    50035: 'HeaderItem', 50036: 'Table', 50037: 'TitleBar', 50038: 'Separator',
    50039: 'SemanticZoom', 50040: 'AppBar',
}


def live_value(raw, pid: int):
    """从原始 IUIAutomationElement 实时取一个属性。

    首批 16 个走类型化 ``Current*`` 访问器（最快）；这批之外的属性按需走
    ``GetCurrentPropertyValue``。缓存元素上后者会回退成缓存值，所以**只**
    对实时元素用它。
    """
    if pid == 30000:
        return raw.GetRuntimeId()
    attr = _LIVE_ATTR.get(pid)
    if attr is None:
        return raw.GetCurrentPropertyValue(pid)
    return getattr(raw, attr)


#: 明细属性表用到的老属性名 -> PropertyId。老库是按 ``Current<Name>`` 的 getter
#: 取的，我们只留这张名字表，取值统一走 :func:`live_value`。PropertyId 取自
#: UIAutomationCore 类型库（``comtypes.gen`` 里的 ``UIA_*PropertyId``），不是猜的。
PROPERTY_NAME_PIDS: dict[str, int] = {
    'AcceleratorKey': 30006,
    'AccessKey': 30007,
    'AnnotationObjects': 30156,
    'AriaProperties': 30102,
    'AriaRole': 30101,
    'AutomationId': 30011,
    'BoundingRectangle': 30001,
    'ClassName': 30012,
    'ControllerFor': 30104,
    'ControlType': 30003,
    'Culture': 30015,
    'DescribedBy': 30105,
    'FlowsTo': 30106,
    'FrameworkId': 30024,
    'FullDescription': 30159,
    'HasKeyboardFocus': 30008,
    'HeadingLevel': 30173,
    'HelpText': 30013,
    'IsContentElement': 30017,
    'IsControlElement': 30016,
    'IsDataValidForForm': 30103,
    'IsEnabled': 30010,
    'IsKeyboardFocusable': 30009,
    'IsOffscreen': 30022,
    'IsPassword': 30019,
    'IsRequiredForForm': 30025,
    'ItemStatus': 30026,
    'ItemType': 30021,
    'LabeledBy': 30018,
    'LandmarkType': 30157,
    'Level': 30154,
    'LiveSetting': 30135,
    'LocalizedControlType': 30004,
    'Name': 30005,
    'NativeWindowHandle': 30020,
    'Orientation': 30023,
    'PositionInSet': 30152,
    'ProviderDescription': 30107,
    'ProcessId': 30002,
    'SizeOfSet': 30153,
}

#: 0.2.22 起的「常用但不进缓存请求」属性：名字 -> PropertyId（复用上面的表）。
#: 这些不塞进 16 项冻结清单（清单是缓存请求/基准/测试的共同前提，改它要评审），
#: 只在 ``Element`` 上按需现取。挑这 11 个的依据是第三方复核的缺口清单：
#: 表单校验（``is_required_for_form`` / ``is_data_valid_for_form``）、
#: 无障碍（``aria_role`` / ``aria_properties`` / ``culture``）、
#: 密码框判断（``is_password``，自动化里必须先认出来别把密码打进日志）、
#: 列表项状态（``item_status`` / ``item_type``）、方向（``orientation``）、
#: provider 归因（``provider_description``，排查「这控件谁画的」）。
EXTRA_PROPERTY_IDS: dict[str, int] = {
    k: PROPERTY_NAME_PIDS[k]
    for k in ('IsPassword', 'IsContentElement', 'IsDataValidForForm',
              'IsRequiredForForm', 'ItemStatus', 'ItemType', 'Orientation',
              'Culture', 'ProviderDescription', 'AriaRole', 'AriaProperties')
}

#: 值本身是「元素引用 / 元素集合」的属性：显示前必须换成名字，别把 COM 指针
#: 交给界面（老库给的是 Control 对象，字符串化后也是一段文字）。
ELEMENT_VALUED_PIDS = frozenset({30018, 30104, 30105, 30106, 30156})


def default_for(pid: int):
    """属性读不到时的空值，口径与 :func:`normalize` 一致。

    什么时候会读不到：``comtypes`` 在 provider 返回 NULL 指针时抛
    ``ValueError('NULL COM pointer access')``。实测来源——``ElementFromPoint``
    落在没有显示器的坐标上（负坐标）、WinForms 未命中的元素、部分 Pattern。
    这些都不是「读失败」，而是「这一项没有值」，不该把整次探测弄挂。
    """
    if pid == 30000:                     # RuntimeId
        return ()
    if pid == 30001:                     # BoundingRectangle
        return None
    if pid in _STR_IDS:
        return ''
    if pid in _BOOL_IDS:
        return False
    return 0


def normalize(pid: int, value):
    """把实时值与缓存值统一成同一口径，两条路径必须过这个函数。"""
    if pid == 30000:                                    # RuntimeId
        if not value:
            return ()
        try:
            return tuple(int(x) for x in value)
        except (TypeError, ValueError):
            return ()
    if pid == 30001:                                    # BoundingRectangle
        if value is None:
            return None
        # 实时路径给的是 RECT 结构（left, top, right, bottom）
        for names in (('left', 'top', 'right', 'bottom'), ('Left', 'Top', 'Right', 'Bottom')):
            if all(hasattr(value, n) for n in names):
                return tuple(int(getattr(value, n)) for n in names)
        # 缓存路径给的是 double[4]：left, top, 宽, 高。统一换成 right/bottom。
        try:
            left, top, width, height = (int(x) for x in value)
        except (TypeError, ValueError):
            return None
        return (left, top, left + width, top + height)
    if pid in _STR_IDS:
        return '' if value is None else str(value)
    if pid in _BOOL_IDS:
        return bool(value)
    if pid in (30002, 30003, 30020):                     # ProcessId / ControlType / HWND
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0
    return value


def control_type_name(control_type: int) -> str:
    """控件类型 ID -> 标准英文名，未知返回 ``Custom``。"""
    return CONTROL_TYPE_NAMES.get(control_type, 'Custom')


#: 反查表：标准英文名 -> 控件类型 ID。
CONTROL_TYPE_IDS: dict[str, int] = {name: cid for cid, name in CONTROL_TYPE_NAMES.items()}


def control_type_id(name: str) -> int:
    """标准英文名 -> 控件类型 ID；不认识的返回 0（= UIA 的「未知」）。"""
    return CONTROL_TYPE_IDS.get(name, 0)


def control_type_legacy_name(control_type: int) -> str:
    """控件类型 ID -> 老库拼法（``Window`` → ``WindowControl``）。

    我们新层一律用 UIA 标准名；但**对外的定位符文本**和既有快照表用的都是
    老拼法（``auto.WindowControl(...)``），两者必须能对上。拼法只在这里定义
    一次，别处不要自己加 ``'Control'`` 后缀。
    """
    return control_type_name(control_type) + 'Control'


#: 老拼法的反查表：``WindowControl`` -> 50032。
CONTROL_TYPE_LEGACY_IDS: dict[str, int] = {
    name + 'Control': cid for cid, name in CONTROL_TYPE_NAMES.items()}

#: 老拼法的正查表：50032 -> ``WindowControl``。
CONTROL_TYPE_LEGACY_NAMES: dict[int, str] = {
    cid: name + 'Control' for cid, name in CONTROL_TYPE_NAMES.items()}


def rect_size(rect) -> tuple[int, int]:
    """``(left, top, right, bottom)`` -> ``(宽, 高)``，负值归零。"""
    if not rect:
        return (0, 0)
    left, top, right, bottom = rect
    return (max(0, right - left), max(0, bottom - top))
