# spycore 公开 API 面（自动生成，别手改）

这份清单由 `_team/api_surface.py` **全包扫描** `spycore` 下所有非下划线模块的
`__all__` 生成；门禁 `tests/test_api_surface.py` 会拿它和现算结果比对——**公开面
变了而快照没更新，门禁就红**。

三条规则：

1. **每个模块都必须显式写 `__all__`**。新加模块不会被漏掉，只会被要求表态。
2. **`__all__ = ()` 是显式声明「内部模块」**：仍可 import，但不承诺任何名字。
3. 表面以 `__all__` 为准。可调用对象必须有 docstring 首行；常量由类型与摘要自动
   描述（如 `dict 常量（12 项）`）。

改名/删除要按弃用流程走（见 README「兼容性与弃用」）：先标记弃用、至少保留两个
小版本、再删，并在修复说明里写清替代品。

```text
[spycore] 15 个
  COINIT_STA	value	int 常量 = 2
  ComJob	class	提交给 COM 线程的一次任务；Tk 只轮询 ``done``，绝不阻塞等结果。
  ComWorker	class	一条长驻线程、一次 CoInitialize：所有复核 COM 调用都在这里串行。
  LiveHit	class	一次鼠标探测的纯数据结果；生命周期只在界面手里，不带 COM 指针。
  RecoverSpec	class	刷新时按上次的树路径与采集矩形重认目标；路径节点必须是纯数据行。
  TargetSeed	class	捕获线程重建目标所需的最小信息；不包含任何 UIA 对象。
  __version__	value	str 常量 = '0.0.0+source'
  live_worker	function	悬停探测专用 STA；和属性读数、复核队列彼此隔离。
  probe_point	function	在工作线程里做一次完整探测，返回纯数据。
  resolve_seed	function	在捕获线程的套间里，把坐标/粒度重建为活元素。
  same_granularity	function	把点到的深层元素还原成采集时的粒度；只在捕获线程里调用。
  shutdown_live_worker	function	关掉进程内那个共享的「实时复核」工作线程（幂等，没起过就直接返回）。
  shutdown_verify_worker	function	关掉进程内那个共享的「复核」工作线程（幂等，没起过就直接返回）。
  taskbar_seed	function	任务栏的纯 Win32 种子：不 import UIA、不碰 COM，启动兜底用。
  verify_worker	function	全进程共用这一条复核线程（惰性创建，退出时 shutdown）。
[spycore.atomic] 10 个
  BUDGET	value	int 常量 = 400
  CONTAINER_TYPES	value	frozenset 常量（17 项）
  LABEL_TYPES	value	frozenset 常量（2 项）
  MAX_LEVELS	value	int 常量 = 24
  area	function	矩形面积；无面积（或空矩形）算 0，不抛错。
  atomic_descend	function	从 ``start`` 往下走，取「包含该点」的最小不可分割节点。
  contains_point	function	标准四边包含：``left <= x < right`` 且 ``top <= y < bottom``。
  ensure_visible	function	终点守门：拾取结果整支「确定隐藏」时，往可见处重选。
  has_area	function	矩形有面积才参与几何判定。
  pair_key	function	镜像配对键（判据降级链，豆包 39 节 B 例）：aid 非空 →
[spycore.com_runtime] 4 个
  ComJob	class	提交给 COM 线程的一次任务；Tk 只轮询 ``done``，绝不阻塞等结果。
  ComWorker	class	一条长驻线程、一次 CoInitialize：所有复核 COM 调用都在这里串行。
  shutdown_verify_worker	function	关掉进程内那个共享的「复核」工作线程（幂等，没起过就直接返回）。
  verify_worker	function	全进程共用这一条复核线程（惰性创建，退出时 shutdown）。
[spycore.live_access] 21 个
  ImmersiveRegionPolicy	class	沉浸界面的可信矩形策略：判定 → 撒谎检测 → 下钻 → 剔除 → 缓存。
  LiveHit	class	一次鼠标探测的纯数据结果；生命周期只在界面手里，不带 COM 指针。
  RecoverSpec	class	刷新时按上次的树路径与采集矩形重认目标；路径节点必须是纯数据行。
  TargetSeed	class	捕获线程重建目标所需的最小信息；不包含任何 UIA 对象。
  band_of	function	GetWindowBand 官方 API；失败/无句柄返回 None。
  is_immersive_band	function	band 值 → 是否沉浸段；None（查不到）不算。
  is_lying_rect	function	rect 覆盖大半判定基准 → 撒谎（UIA/Win32 对沉浸宿主都会这样）。
  live_worker	function	悬停探测专用 STA；和属性读数、复核队列彼此隔离。
  monitor_area	function	hwnd 所属显示器的像素面积；无句柄/查询失败返回 0（回退虚拟屏）。
  probe_point	function	在工作线程里做一次完整探测，返回纯数据。
  refine_to_atomic	function	从命中元素往下走，取「包含该点」的最小不可分割控件。
  resolve_point_granularity	function	「点 → 活元素」的唯一漏斗：命中 + 原子细化 + 粒度对齐。
  resolve_seed	function	在捕获线程的套间里，把坐标/粒度重建为活元素。
  same_granularity	function	把点到的深层元素还原成采集时的粒度；只在捕获线程里调用。
  screen_area	function	虚拟屏面积；查询失败返回 0（调用方跳过精化）。
  shutdown_live_worker	function	关掉进程内那个共享的「实时复核」工作线程（幂等，没起过就直接返回）。
  taskbar_seed	function	任务栏的纯 Win32 种子：不 import UIA、不碰 COM，启动兜底用。
  trim_outlier_rects	function	剔除把并集边独占撑出的「隐形叠层」矩形，返回保留列表。
  type_key	function	控件类型名比对键：``Window`` 与 ``WindowControl`` 视作同一类型。
  union_rect	function	矩形并集包围盒；空集返回 None。
  window_identity	function	hwnd 的进程代次身份 ``(pid, 进程创建 ticks)``；失败/无句柄返回 None。
[spycore.uiapi] 3 个
  Node	class	一个控件节点的快照。无 COM 引用，可跨线程、可序列化。
  UiaSession	class	一个 UIA 会话 = 一条 COM 线程 + 一张句柄表。
  build_tree	function	展开 ``root`` 的子树。
[spycore.uiapp] 17 个
  Element	class	一个 UIA 元素的句柄。线程绑定：只在持有它的 COM 线程上使用。
  Event	class	一条事件：纯数据 + 一个只在回调内有效的元素。
  EventBus	class	一条事件线程 + 若干订阅。默认懒启动，``close()`` 收摊。
  PROPERTY_IDS	value	dict 常量（16 项）
  Runtime	class	IUIAutomation 的唯一持有者。仅在 COM 工作线程上创建与使用。
  Subscription	class	一条订阅：``get()`` 拿事件，``close()`` 退订。可当上下文管理器用。
  UiaAccessDenied	class	权限不足：UIPI 隔离、受保护进程、管理员窗口。不要尝试绕过。
  UiaCancelled	class	调用方取消。
  UiaError	class	所有 UIA 层异常的基类。``hresult`` 为 None 表示不是 COM 抛出来的。
  UiaNotFound	class	按条件查不到元素。多数情况下是正常的业务结果，不是故障。
  UiaPatternUnsupported	class	目标控件不支持该 Pattern。属于能力边界，不要重试。
  UiaStale	class	元素句柄已失效（界面重建、列表刷新）。需要按定位链重新解析。
  UiaTargetGone	class	目标进程已退出或 RPC 断开。
  UiaTimeout	class	等待或调用超过预算。可重试。
  UiaWrongThread	class	Element 在非创建线程上被使用（``SPYCORE_STRICT_THREAD=1`` 时才抛）。
  event_id_of	function	名字 / 别名 / 整数 → 事件 id。认不出来抛 ``UiaError`` 并列出可用名。
  wait_for	function	建一条临时事件总线，等一条事件，然后收摊。
[spycore.verdict] 5 个
  VerdictIndex	class	证据访问器 → 每节点裁决（懒计算 + 缓存）。
  area	function	矩形面积；无面积（或空矩形）算 0，不抛错。
  has_area	function	矩形有面积才参与几何判定。
  merge_off	function	支链可见性三态合并：任一真 off → True；否则有未知 → ``None``；
  pair_key	function	镜像配对键（判据降级链，豆包 39 节 B 例）：aid 非空 →
[spycore.uiapi.cache_walk] 1 个
  walk_cached	function	先序遍历一棵已缓存的子树。
[spycore.uiapi.guard] 1 个
  ProcessGuard	class	每 N 个节点检查一次目标进程是否还活着。
[spycore.uiapi.session] 2 个
  UiaSession	class	一个 UIA 会话 = 一条 COM 线程 + 一张句柄表。
  element_at_point	function	「屏幕点 → 活 ``Element``」的**唯一实现**（同步、当前线程）。
[spycore.uiapi.walk] 3 个
  Node	class	一个控件节点的快照。无 COM 引用，可跨线程、可序列化。
  build_tree	function	展开 ``root`` 的子树。
  node_from	function	从一个（通常已缓存的）Element 取快照。属性读取顺序按缓存局部性排。
[spycore.uiapp.actions] 17 个
  Action	class	Action(name, pattern, member, args)
  ActionUnsupported	class	这个元素做不了这个动作（能力边界，不是程序错误）。
  VERIFY_MODES	value	tuple 常量（3 项）
  action	function	造一个动作对象。``pattern``/``member`` 为空时按元素级动作分派。
  apply	function	执行一个动作；不认识/做不到都抛 :class:`ActionUnsupported`。
  can_apply	function	只问不动：这个元素支不支持这个动作（界面用来灰按钮）。
  click	function	点一下元素：能用模式就用模式，不行才退坐标点击。返回用掉的路径名。
  close_window	function	关窗（走 ``WindowPattern.Close``）。没有该模式的不是窗口，抛 ActionUnsupported。
  collapse	function	收起，同上。
  expand	function	展开（树项 / 下拉 / 折叠面板）。走 ``ExpandCollapsePattern.Expand``。
  expand_state	function	展开状态（0 收起 / 1 展开 / 2 部分 / 3 叶子），``CurrentExpandCollapseState``。
  get_value	function	读值。不支持 Value 时抛 ActionUnsupported，读不到抛 ``UiaError``。
  is_selected	function	该项是否已选中；不支持 SelectionItem 时抛 ActionUnsupported。
  select	function	选中项（列表项 / 选项卡 / 树项）。走 ``SelectionItemPattern.Select``。
  set_value	function	写入值（编辑框 / 组合框）。走 ``ValuePattern.SetValue``。
  toggle	function	切换（复选框 / 开关）。走 ``TogglePattern.Toggle``，返回切换后的状态。
  toggle_state	function	当前切换状态（0 关 / 1 开 / 2 混合），走 ``TogglePattern.CurrentToggleState``。
[spycore.uiapp.capture] 12 个
  Match	class	一次命中的结果：屏幕坐标 + 相似度。
  Shot	class	一张截下来的图：宽高 + **BGRA** 原始字节（顶行在前）。
  Template	class	要找的那块图：宽高 + BGRA 字节（与 :class:`Shot` 同一套口径）。
  bmp_bytes	function	把 :class:`Shot` 编成 24 位 BMP 字节（每行按 4 字节对齐）。
  find_anywhere	function	``find_image`` 的「先截图再找」版本：不给 shot，直接抓 ``region``。
  find_anywhere_center	function	``find_anywhere`` 的简化版：只要命中中心。
  find_image	function	在屏幕（或给定的 :class:`Shot`）里找模板，返回命中的 :class:`Match` 列表。
  find_image_center	function	只要命中中心：找到返回 ``(x, y)``，没找到 ``None``。
  grab	function	截屏幕上的一块：``rect=(left, top, right, bottom)``，默认整块虚拟桌面。
  grab_window	function	截一个窗口（``PrintWindow`` + ``PW_RENDERFULLCONTENT``）：被遮住也能拿到内容。
  save_bmp	function	存成 BMP，返回写入字节数。
  virtual_screen	function	虚拟屏幕矩形 ``(left, top, width, height)``（物理像素）。
[spycore.uiapp.diag] 6 个
  REASONS	value	dict 常量（12 项）
  counters	function	当前计数快照（拷贝，改它不影响内部状态）。
  describe	function	把键翻译成人话；未登记的键返回一句带「未登记」的说明，方便直接贴进报告。
  record	function	记一笔降级。键应在 :data:`REASONS` 里；未知键也记（不抛），但门禁会红。
  reset	function	清零。测试与长跑业务分段统计时用。
  total	function	所有降级次数之和。为 0 表示这一段业务全程走的是快路。
[spycore.uiapp.element] 1 个
  Element	class	一个 UIA 元素的句柄。线程绑定：只在持有它的 COM 线程上使用。
[spycore.uiapp.errors] 15 个
  UiaAccessDenied	class	权限不足：UIPI 隔离、受保护进程、管理员窗口。不要尝试绕过。
  UiaCancelled	class	调用方取消。
  UiaError	class	所有 UIA 层异常的基类。``hresult`` 为 None 表示不是 COM 抛出来的。
  UiaNotFound	class	按条件查不到元素。多数情况下是正常的业务结果，不是故障。
  UiaPatternUnsupported	class	目标控件不支持该 Pattern。属于能力边界，不要重试。
  UiaStale	class	元素句柄已失效（界面重建、列表刷新）。需要按定位链重新解析。
  UiaTargetGone	class	目标进程已退出或 RPC 断开。
  UiaTimeout	class	等待或调用超过预算。可重试。
  UiaWrongThread	class	Element 在非创建线程上被使用（``SPYCORE_STRICT_THREAD=1`` 时才抛）。
  classify	function	把底层异常翻译成本层异常。已经是本层异常的原样返回。
  is_element_gone	function	**探针型**入口用：这个元素/句柄已经拿不到了，应当回 ``None`` 而不是抛。
  is_invalid_arg	function	``E_INVALIDARG (0x80070057)`` —— provider 说「这个参数不对」。
  is_no_clickable_point	function	这个异常是不是「拿不到可点击的点」——询问型探针应当据此回 ``None``。
  is_null_pointer	function	comtypes 把「NULL 指针」当 ValueError 抛，而不是返回 None。
  is_stale	function	元素在遍历途中失效：列表刷新、界面重建、provider 换了底层元素。
[spycore.uiapp.events] 13 个
  ALIASES	value	dict 常量（15 项）
  EVENT_IDS	value	dict 常量（32 项）
  EVENT_NAMES	value	dict 常量（32 项）
  Event	class	一条事件：纯数据 + 一个只在回调内有效的元素。
  EventBus	class	一条事件线程 + 若干订阅。默认懒启动，``close()`` 收摊。
  PendingSubscription	class	一次**还没注册完**的订阅。由 :meth:`EventBus.listen_nowait` 立刻返回。
  SCOPES	value	dict 常量（4 项）
  STRUCTURE_CHANGES	value	dict 常量（5 项）
  Subscription	class	一条订阅：``get()`` 拿事件，``close()`` 退订。可当上下文管理器用。
  event_id_of	function	名字 / 别名 / 整数 → 事件 id。认不出来抛 ``UiaError`` 并列出可用名。
  event_name_of	function	id → 名字；没登记过的 id 回 ``f'Event{id}'``。
  prewarm	function	把本进程「第一次注册事件」的固定开销提前付掉，并把这笔账单独记下来。
  wait_for	function	建一条临时事件总线，等一条事件，然后收摊。
[spycore.uiapp.input] 16 个
  click	function	在物理坐标点一下（不改光标位置以外的输入状态）。
  click_center	function	在一个 ``(left, top, right, bottom)`` 矩形中心点一下，返回点到的坐标。
  cursor_pos	function	当前光标的物理屏幕坐标；拿不到时返回 ``None``（调用方退回直接定位）。
  drag	function	从 ``start`` 拖到 ``end``（物理像素）：按下 → 走 → 抬起。
  human_like	function	只在一段代码里拟人，退出自动还原::
  human_like_profile	function	当前拟人配置快照（开关 + 步数 + 总时长）。
  move_to	function	把光标移到物理像素 ``(x, y)``。
  normalize	function	物理像素 → SendInput 的 0~65535 绝对坐标。
  parse_keys	function	把 ``'abc{ENTER}{SHIFT}a'`` 拆成 ``[('text','a'), ('key','ENTER'), ...]``。
  pixel_color	function	取屏幕上某点的颜色 ``(r, g, b)``；坐标不在任何显示器上返回 None。
  send_keys	function	发一串按键：命名键逐个按，普通文本整段按字符发。
  send_text	function	按字符发（走 UNICODE 扫描码，不受输入法/键盘布局影响）。
  send_vk	function	按一次虚拟键码（``0x41`` 即 A）：按下 + 抬起，不做组合键。
  set_human_like	function	开关拟人轨迹，返回**改动前**的配置，便于改回来。
  virtual_screen	function	虚拟屏幕矩形 ``(left, top, width, height)`` —— 多显示器合成后的整块。
  wheel	function	滚轮：``clicks`` 正数向上/向右，负数向下/向左；一格 = 1。
[spycore.uiapp.locator] 16 个
  BAD_PLAN	value	str 常量 = 'bad_plan'
  BUDGET	value	str 常量 = 'budget'
  DIAG_DEPTH	value	str 常量 = 'depth'
  DIAG_GAVE_UP	value	str 常量 = 'gave_up'
  DIAG_INDEX	value	str 常量 = 'index'
  LayerDiag	class	一条链上**某一层**的断点证据。
  Level	class	一层搜索条件：控件类型 + 身份属性 + 序号 + 深度。
  LocatorError	class	计划不合法（不是「没找到」，是「这条计划没法执行」）。
  MISS	value	str 常量 = 'miss'
  WalkResult	class	一次走链的结果。``reason`` 只在失败时有效（MISS / BAD_PLAN / ERROR /
  diagnose	function	逐层走一遍，把**第一次断掉的那一层**的证据带回来。
  find_all	function	在 ``parent`` 的子树里找这一层的全部命中（按树序）。
  find_one	function	``foundIndex`` 那一个；拿不到返回 ``None``。
  level_of	function	把一组**关键字条件**建成 :class:`Level`（:func:`find_one` 的便捷入口用）。
  parse	function	把 ast 计划翻成 :class:`Level` 序列；不合法的计划抛 :class:`LocatorError`。
  walk	function	按计划逐层搜索，返回走过的每一层命中的元素（含根层）。
[spycore.uiapp.metrics] <内部模块，__all__ 为空>
[spycore.uiapp.patterns] 4 个
  PATTERN_IDS	value	dict 常量（12 项）
  interface_name	function	PatternId -> 强类型接口名（在 ``comtypes.gen.UIAutomationClient`` 里取）。
  pattern_id	function	名字 -> PatternId（全量），未知返回 0。
  pattern_name	function	PatternId -> 名字（全量反查），未知返回空串。
[spycore.uiapp.props] 14 个
  CONTROL_TYPE_LEGACY_IDS	value	dict 常量（41 项）
  CONTROL_TYPE_LEGACY_NAMES	value	dict 常量（41 项）
  ELEMENT_VALUED_PIDS	value	frozenset 常量（5 项）
  IDENTITY_FIELD_KEYS	value	tuple 常量（5 项）
  PROPERTY_IDS	value	dict 常量（16 项）
  PROPERTY_NAME_PIDS	value	dict 常量（40 项）
  build_tree_cache_request	function	整树缓存请求的**唯一**构造点。
  control_type_id	function	标准英文名 -> 控件类型 ID；不认识的返回 0（= UIA 的「未知」）。
  control_type_legacy_name	function	控件类型 ID -> 老库拼法（``Window`` → ``WindowControl``）。
  control_type_name	function	控件类型 ID -> 标准英文名，未知返回 ``Custom``。
  default_for	function	属性读不到时的空值，口径与 :func:`normalize` 一致。
  live_value	function	从原始 IUIAutomationElement 实时取一个属性。
  normalize	function	把实时值与缓存值统一成同一口径，两条路径必须过这个函数。
  rect_size	function	``(left, top, right, bottom)`` -> ``(宽, 高)``，负值归零。
[spycore.uiapp.quick] 18 个
  com_apartment	function	在当前线程建 COM 套间，退出时还原。可嵌套（``CoInitialize`` 计数）。
  element_from_cursor	function	当前光标下的元素（老库 ``ControlFromCursor``）。需在当前线程 COM 上下文里用。
  element_from_handle	function	窗口句柄对应的元素（老库 ``ControlFromHandle``）。需在当前线程 COM 上下文里用。
  element_from_point	function	屏幕坐标 ``(x, y)`` 处的元素（老库 ``ControlFromPoint``）。需在当前线程 COM 上下文里用。
  find_top_window	function	按顶层窗口名**精确**找一次；找不到返回 ``None``。
  focused_element	function	当前键盘焦点元素（老库 ``GetFocusedControl``）。需在当前线程 COM 上下文里用。
  identify	function	把一个元素压成纯数据 ``{type, name, aid, class_name, runtime_id}``。
  peek_at_cursor	function	自带 COM 上下文的「光标下是什么」：纯数据，任意线程可调。
  peek_at_point	function	自带 COM 上下文的点探：返回 :func:`identify` 的纯数据，任意线程可调。
  rect_cross_check	function	窗口元素的矩形：读 UIA 的，再与 Win32 对一遍，不一致就打标。
  root_children	function	桌面直接子级，通常就是顶层窗口。调用方自己管 COM 上下文。
  root_element	function	桌面根元素（当前线程，需在 :func:`com_apartment` 里用）。
  top_level	function	一次问完顶层窗口的身份：``[{type, name, aid, class_name, runtime_id}]``。
  warmup	function	在当前线程做一次「绑定类型库 + 取桌面根」的空转，返回是否成功。
  win32_class_name	function	窗口类名（``GetClassNameW``）；读不到返回空串。
  win32_process_id	function	窗口所属进程 id（``GetWindowThreadProcessId``）；读不到返回 0。
  win32_rect	function	窗口矩形 ``(left, top, right, bottom)``；句柄不在了返回 ``None``。
  window	function	按顶层窗口名**精确**取到**元素**（不是身份数据）；没有返回 ``None``。
[spycore.uiapp.runtime] 3 个
  Runtime	class	IUIAutomation 的唯一持有者。仅在 COM 工作线程上创建与使用。
  drop_thread_runtime	function	线程退出前放掉本线程的 Runtime（CoUninitialize 之前调用）。
  thread_runtime	function	当前线程的 Runtime：**一个 COM 线程一份**，绝不跨线程传。
[spycore.uiapp.screen] 7 个
  contains_point	function	点是否落在虚拟屏内（左闭右开）。``bounds`` 可注入，便于回放测试。
  monitor_dpis	function	每块显示器的有效 DPI 列表（如 ``[96, 120]``＝主屏 100%、副屏 125%）。
  physical_coords	class	``with physical_coords():`` —— 在这段里读/写的坐标都是**物理像素**。
  pin_thread_dpi_awareness	function	把**当前线程**钉成 per-monitor DPI 感知，返回原上下文（失败返回 None）。
  refresh_thread_dpi_state	function	丢掉本线程的 DPI 上下文缓存和「全屏是否 96 DPI」的缓存，下次判断重新采样。
  restore_thread_dpi_awareness	function	还原 :func:`pin_thread_dpi_awareness` 之前的行为。``token`` 为 None 时不动。
  virtual_bounds	function	虚拟屏 ``(left, top, right, bottom)``：所有显示器的并集。
[spycore.uiapp.typelib] <内部模块，__all__ 为空>
[spycore.uiapp.wait] 8 个
  find_first	function	在 ``parent`` 下轮询查找第一个命中项；等不到抛 :class:`UiaTimeout`。
  run_with_deadline	function	在守护线程里执行 ``call()``，到点就抛 :class:`UiaTimeout` —— **硬**截止。
  wait_change	function	等到 ``read()`` 变得**不等于** ``base``；返回实际等了多久（秒）。
  wait_exists	function	等到元素可访问；超时抛 :class:`UiaTimeout`。返回元素本身，便于链式。
  wait_gone	function	等到元素失效（窗口关闭、列表刷新）；超时抛 :class:`UiaTimeout`。
  wait_until	function	轮询到 ``predicate()`` 为真；超时抛 :class:`UiaTimeout`。
  wait_value	function	等到 ``ValuePattern`` 读回等于 ``expected``；返回实际等了多久（秒）。
  window	function	等某个标题的顶层窗口出现；等到返回 :class:`Element`，等不到抛 :class:`UiaTimeout`。
[spycore.uiapp.window] 9 个
  close	function	投递 ``WM_CLOSE``（不阻塞、不强杀）。关没关掉请看 :func:`wait_gone`。
  foreground	function	把窗口置前。被系统前台锁挡下时返回 False（这不是错误，是策略）。
  hwnd_of	function	取出 HWND：int 原样返回，元素读 ``native_window_handle``。
  is_minimized	function	窗口是否处于最小化（``IsIconic``）。
  maximize	function	最大化窗口（``ShowWindow(SW_MAXIMIZE)``）。返回系统的布尔结果。
  minimize	function	最小化窗口（``ShowWindow(SW_MINIMIZE)``）。返回系统的布尔结果。
  rect	function	屏幕坐标 ``(left, top, right, bottom)``；取不到返回 ``None``。
  show	function	显示窗口；``restore=True`` 时连最小化一起还原。
  title	function	窗口标题（``GetWindowTextW``）。空标题返回空串。
[spycore.uiapp.worker] <内部模块，__all__ 为空>
```
