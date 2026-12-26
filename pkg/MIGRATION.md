# 从 `uiautomation` 迁到 `spycore`

只列**最常用的那批**，每一条都在本机真跑过（`tests/test_migration_doc.py` 会校验本文件里
出现的每个 `spycore` 符号真的存在，不存在就红）。老包那套 Win32 工具箱（截图、剪贴板、
进程枚举、全局热键）我们**不实现**，见 README「不做什么」。

## 1. 拿窗口

| 老包 | spycore | 说明 |
|---|---|---|
| `auto.WindowControl(Name='记事本')` | `quick.window('记事本')` | 先 `FindWindowW` 拿句柄再 `ElementFromHandle`，本机 1.3 ms；`cached=True` 时不吃快路 |
| `auto.WindowControl(Name='x', searchDepth=1)` | `quick.window('x')` | 快路本身就只认顶层标题 |
| 需要 hwnd/标题/类名一起看 | `quick.find_top_window('x')` | 返回 **dict**（六键，含 `hwnd`），要 Element 就用 `find_top_window('x', as_element=True)` 或 `quick.window`；dict 可跨线程，Element 不可 |
| `auto.ControlFromHandle(hwnd)` | `quick.element_from_handle(hwnd)` | 拿不到回 `None` |
| `auto.ControlFromPoint(x, y)` | `quick.element_from_point(x, y)` | 屏外/失败回 `None`，不编假坐标 |
| `auto.GetFocusedControl()` | `quick.focused_element()` | 任意线程可调 |
| `auto.GetRootControl()` | `quick.root_element()` | 桌面根 |
| 桌面下所有顶层窗口 | `quick.top_level()` / `quick.root_children()` | 后者是便利封装 |

## 2. 找控件

| 老包 | spycore | 说明 |
|---|---|---|
| `win.Control(Name='确定')`（惰性，`.Exists()` 才真搜） | `win.find_first(name='确定')` | 我们**不做惰性对象**，一次调用就是一次真查；找不到回 `None` |
| `win.Control(Name='x', searchDepth=1)` | `win.find_first(name='x', depth=1)` | `depth=1` 走 provider 原生 `Children`，426 元素靶上 87.8 ms vs 1698 ms |
| `win.GetChildren()` | `win.children()` | `cached=True` 时读属性是纯内存 |
| 整棵子树 | `win.descendants()` | WinForms 上缓存档并不更快，见 README |
| 批量按属性 | `win.find_all(name=..., control_type=..., automation_id=..., class_name=...)` | `control_type` 要**整数 id**：`control_type_id('Button')` |
| `ctrl.GetParentControl()` | `ctrl.parent()` | **原始视图**，与建树同一视图（控件视图会错层） |
| `auto.ControlsAreSame(a, b)` | `a.same(b)` | 任一方失效抛 `UiaStale`，不返回 `False` |
| `ctrl.Exists()`（不带超时） | `ctrl.is_enabled` / 重新 `find_first` | 我们不提供「存在性」假象：元素没了就是 `UiaStale` |
| `ctrl.Exists(maxSearchSeconds, searchIntervalSeconds)` | `wait.find_first(parent, timeout, interval, **条件)` | **命中返回元素本身**；等不到抛 `UiaTimeout`（消息带轮询次数） |
| 等一个新窗口弹出 | `wait.window('另存为', 3.0)` | 走 `FindWindowW` 快路，标题完全相等匹配 |
| `ctrl.GetLastChildControl()` | `ctrl.last_child()` | 语义对齐；**实测比 `children()[-1]` 慢 3×**（provider 内部照样整批枚举），只要末子仍用 `children()[-1]` |
| `ctrl.GetNextSiblingControl()` | `ctrl.next_sibling()` | 实测 1.4 ms vs `children()[1]` 33.0 ms（**24×**），遍历同级项优先用它 |
| `ctrl.GetPreviousSiblingControl()` | `ctrl.previous_sibling()` | 同上 |

## 3. 读属性

| 老包 | spycore |
|---|---|
| `ctrl.Name` | `ctrl.name` |
| `ctrl.ClassName` | `ctrl.class_name` |
| `ctrl.AutomationId` | `ctrl.automation_id` |
| `ctrl.ControlTypeName` | `ctrl.control_type_name`（或 `ctrl.control_type` 拿 id） |
| `ctrl.BoundingRectangle` | `ctrl.rect` |
| `ctrl.ProcessId` | `ctrl.process_id` |
| `ctrl.RuntimeId` | `ctrl.runtime_id` |
| `ctrl.NativeWindowHandle` | `ctrl.native_window_handle` |
| `ctrl.GetValuePattern().Value` | `actions.get_value(ctrl)`（拿不到抛 `UiaPatternUnsupported`） |
| `ctrl.GetTextPattern().DocumentRange.GetText()` | `ctrl.text()` / `ctrl.document_text()` |
| 身份四件套 | `quick.identify(ctrl)` → `{type, name, aid, class_name, runtime_id}` |
| `ctrl.IsPassword` | `ctrl.is_password` |
| `ctrl.IsContentElement` | `ctrl.is_content_element` |
| `ctrl.IsRequiredForForm` | `ctrl.is_required_for_form` |
| `ctrl.IsDataValidForForm` | `ctrl.is_data_valid_for_form`（读不到按 `True`，不冤判） |
| `ctrl.ItemStatus` / `ctrl.ItemType` | `ctrl.item_status` / `ctrl.item_type` |
| `ctrl.Orientation` | `ctrl.orientation`（0 不定 / 1 横 / 2 竖） |
| `ctrl.Culture` | `ctrl.culture`（LCID，2052 = zh-CN） |
| `ctrl.ProviderDescription` | `ctrl.provider_description` |
| `ctrl.AriaRole` / `ctrl.AriaProperties` | `ctrl.aria_role` / `ctrl.aria_properties` |

## 4. 动手

| 老包 | spycore | 说明 |
|---|---|---|
| `ctrl.Click()` | `actions.click(ctrl)` | 优先 Invoke/LegacyIAccessible，不支持才物理点；**不加 `waitTime` 睡眠** |
| `ctrl.Click()` 但要物理点 | `input.click_center(ctrl.rect)` 或 `actions.click(ctrl)`（无 Invoke 时自动物理） | 需要真鼠标事件时用第一种 |
| `ctrl.SetValue('x')` | `actions.set_value(ctrl, 'x')` | 老包 `SetValue` 默认 `waitTime=0.5`，我们**不睡**（40 倍差就是这么来的） |
| `ctrl.SendKeys('abc')` | `actions.click(ctrl)` 后 `input.send_text('abc')` | 我们的按键是进程级 SendInput，**先自己聚焦**；不想聚焦就 `set_value` |
| `ctrl.SendKeys('{Ctrl}a')` | `input.send_keys('{Ctrl}a')` | 语法见 README「按键语法」 |
| `ctrl.GetTogglePattern().Toggle()` | `actions.toggle(ctrl)` | 状态读 `actions.toggle_state(ctrl)` |
| `ctrl.GetExpandCollapsePattern().Expand()` | `actions.expand(ctrl)` / `actions.collapse(ctrl)` | 状态读 `actions.expand_state(ctrl)` |
| `ctrl.GetSelectionItemPattern().Select()` | `actions.select(ctrl)` | 选中态读 `actions.is_selected(ctrl)` |
| 关窗口 | `actions.close_window(ctrl)` | |
| 拟人化鼠标 | `input.set_human_like(True)`（全局开关，**默认关**） | 单次可用 `actions.click(ctrl, human=True)` |

## 5. 线程与 COM（这是最容易踩的坑）

老包把 COM 初始化藏在模块 import 里，随便哪个线程都能用；spycore 要求**显式**：

```python
from spycore.uiapp import quick

with quick.com_apartment():          # 起一个 STA 线程并持有 runtime
    win = quick.window('记事本')
    ...
```

- 同一 `Element` 只能在创建它的线程上使用（越界默认 `RuntimeWarning`，`SPYCORE_STRICT_THREAD=1` 直接抛）。
- 需要跨线程就把**标识**（标题/hwnd/定位符）传过去，在新线程里重新解析。
- `quick.peek_at_point()` / `quick.peek_at_cursor()` 是例外：任意线程可调，只回几个字节。

## 6. 老包没有、我们有的

- `depth=1` 的原生一层搜索（见上）。
- `prime_subtree()`：一次子树缓存，之后 `children()` 走本地结构展开。
- `summary()` / `identify()`：一次性拿身份摘要，给日志和归因用。
- 明确的降级可见性：provider 拒绝缓存请求会给 `RuntimeWarning`，不装成正常。
- `input.wheel(clicks, x=None, y=None, *, horizontal=False)`：滚轮（老包完全没有）。
  一格 = 120，负值向下/向左；不给坐标就不动光标。**负值必须走补码**，否则 ctypes 抛。
- `input.click(..., button='middle')`：中键（关标签页、CAD 平移）。
- 坐标落点**像素级精确**：`input.move_to(x, y)` 默认走 `SetCursorPos`。老包 `Control.Click()`
  内部也是 `SetCursorPos`，所以这条是对齐而不是新花样；本层 0.2.25 及以前用 `SendInput`
  的 0~65535 绝对坐标，双屏机上会偏 0~3 px（点 1 px 宽目标直接点空）。真要 `SendInput`
  产生的输入流（Raw Input）就写 `move_to(x, y, raw=True)`，代价是回到那 0~3 px。
- `input.drag(start, end, *, button='left', steps=0, human=None)`：拖放。`steps=0`
  直接两点；`steps>=2` 分步移动（插件/画布类拖拽认路径，一次瞬移常被丢）。
  抬起在 `finally` 里补发，中途出错也不会把系统留在「按住」状态。
- `input.pixel_color(x, y)`：屏幕取色 `(r, g, b)`，用的是**看得见的那一层**；
  判断「控件画成什么颜色」比读 `BoundingRectangle` 猜靠谱。屏幕外返回 `None`。
- `capture.grab(rect=None)` / `capture.grab_window(win)`：截图，返回 `Shot`
  （`.width/.height/.pixel/.color_at/.to_rgb/.save`）。`grab_window` 走
  `PrintWindow` + `PW_RENDERFULLCONTENT`，被别的窗口盖住也拿得到内容；窗口最小化时
  某些程序返回全黑，本层**不**替你还原窗口（会改桌面状态）。
- `capture.bmp_bytes(shot)` / `capture.save_bmp(shot, path)`：24 位 BMP 存盘，
  **不引入 Pillow**。要 PNG 在外面自己转 —— 本包不把图像库变成依赖。
- `locator.find_one(parent, name='保存', sub_name=..., regex_name=..., found_index=2, depth=1)`：
  老包 `SearchControl(searchFromControl=..., SubName=..., RegexName=..., foundIndex=...)` 的对应物。
  **精确条件 + `found_index=1` 才是一次往返**；`sub_name` / `regex_name` / `found_index!=1` 都
  必须整批拉回再本地筛 —— 迁移能跑，但别拿它当性能入口（0.2.24）。
- `quick.find_top_window(title)` 的 dict 多一个 `hwnd` 键；`quick.find_top_window(title,
  as_element=True)` 直接给活元素，与 `quick.window` 等价。`FindWindow`/`FindWindowEx` 那种
  「先拿句柄再到处传」的写法，到这里就是「拿 hwnd 键 / 拿元素」二选一（0.2.24）。
