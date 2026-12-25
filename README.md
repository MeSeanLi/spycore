# spycore

**A fast, low-overhead Windows UI Automation (UIA) layer for Python.** Talks straight to `IUIAutomation` through `comtypes` — no `uiautomation`, no `pywinauto`, no Win32 wrapper baggage. Built for tools that need the *whole* control tree quickly: desktop RPA, control inspectors, accessibility probes, test harnesses.

- Whole-subtree cached build in one call (`prime_subtree`), then per-level expansion is a local `GetCachedChildren`
- Owns its COM apartment and worker model; property reads / actions / verification each get the right thread
- Caches only the 7 properties a tree actually needs — a leaner cache request means a cheaper provider round trip
- One error family (`UiaError` / `UiaStale` / `UiaNotFound` / `UiaPatternUnsupported`), so “unreadable” never silently looks like “empty”
- Same-scope benchmark vs `uiautomation 2.0.29`: **tree build 1.7×–5.3× faster** (Notepad 1.7×, Excel 4.6×, Task Manager 5.3×, Resource Monitor 3.2×); single-node micro-ops trade blows in `0.89×–1.60×` — that part is UIA’s own control-view provider, and it is stated, not hidden

> 中文文档见下文。关键词 / keywords: UI Automation, UIAutomation, IUIAutomation, Windows automation, COM, comtypes, accessibility, control tree, RPA, desktop testing, AutomationId, ControlType, cached subtree.

直接对 `IUIAutomation` 编程的 Windows UI Automation 层。纯 Python + comtypes，**不依赖 `uiautomation`、`pywinauto` 等封装包**。

- 一次调用建完整棵子树缓存（`prime_subtree`），之后逐层展开全是本地 `GetCachedChildren`
- 自己管 COM 套间与工作线程，属性读取、动作、复核各有独立线程模型
- 默认只缓存 7 个建树必需属性，其余属性按需现问 —— 缓存请求越瘦，provider 越省
- 错误统一成 `UiaError` 家族（`UiaStale` / `UiaNotFound` / `UiaPatternUnsupported` …），不把「读不到」当成「没有」

> 状态：`0.2.6`，API 仍在收敛。第一个消费者是桌面控件侦察工具 GlobalControlSpy。变更见文末「版本」。

## 安装

**当前未上传 PyPI**，从 Release 里的轮子装：

```powershell
# 直接装 GitHub Release 上的轮子
pip install https://github.com/MeSeanLi/spycore/releases/download/v0.2.6/spycore-0.2.6-py3-none-any.whl

# 或先下载再离线装（comtypes / psutil 需能装得上或已预装）
pip install spycore-0.2.6-py3-none-any.whl
```

从源码装（本仓库即发布仓库，只安装 `spycore` 包）：`pip install .`

要求：Windows 10/11、Python ≥ 3.10、`comtypes ≥ 1.4`、`psutil ≥ 5.9`。注意 Python 3.14 的 venv 默认不带 `setuptools`，从源码装/打轮子请用另有 setuptools 的解释器。

## 30 秒上手

```python
from spycore.uiapp.quick import com_apartment, root_element, find_top_window
from spycore.uiapi.walk import build_tree

with com_apartment():                      # 建 COM 套间，退出自动还原
    hit = find_top_window("资源监视器")     # 一次 FindFirst，约 6 ms
    win = root_element().find_first(scope=2, name="资源监视器")

    node, truncated = build_tree(win, cached=True)   # 一口气建整棵子树
    print(node.iter_descendants().__class__)         # 生成器，逐个产出
    print(len(list(node.iter_descendants())), truncated)
```

`pkg/examples/demo.py`（源码树内，不打进 wheel）是一个只用 spycore、不 import 任何产品代码的完整例子。

## API 速览

| 你要做的事 | 用法 |
|---|---|
| 建/还原 COM 套间 | `quick.com_apartment()` |
| 并发前预热（强烈建议） | `quick.warmup()` |
| 取 Pattern（强类型） | `el.pattern(10009)` → `IUIAutomationWindowPattern`；`typed=False` 拿裸接口，`pattern_id/pattern_name/interface_name` 在 `uiapp.patterns` |
| 桌面根 / 顶层窗口 | `quick.root_element()`、`quick.root_children()`、`quick.find_top_window(title)`、`quick.top_level()` |
| 按名/属性找控件 | `el.find_all(scope=..., cached=..., name=..., automation_id=..., control_type=...)`、`el.find_first(...)` |
| 取直接子级 | `el.children()`（控件视图）、`el.raw_children()`（raw 视图） |
| 建整棵树 | `uiapi.walk.build_tree(el, max_depth=, max_nodes=, should_descend=, on_node=, cached=True)` |
| 读属性 | `el.name / rect / automation_id / class_name / control_type / is_enabled / is_offscreen / runtime_id`，或底层 `props.live_value(raw, pid)` |
| 读文本 | `el.text()`（Text 正文 → Value → Name）、`el.document_text()`（只要 Text 正文，没有就抛 `UiaPatternUnsupported`） |
| 动作（通用） | `uiapp.actions.apply(el, action)`；动作对象可以直接用现成常量 `actions.INVOKE / CLICK / DOUBLE_CLICK / RIGHT_CLICK / SET_FOCUS / EXISTS / EXPAND / COLLAPSE / TOGGLE / SELECT / SET_VALUE`，或用 `actions.action(name, pattern=, member=, args=)` 自造。`can_apply(el, action)` 只问不动（界面灰按钮用） |
| 动作（成品） | `actions.select / toggle / expand / collapse / set_value(el, 'x') / get_value / close_window`，另有 `is_selected / toggle_state / expand_state` |
| 等待 | `uiapp.wait.wait_until(pred, timeout=5)`、`wait_exists(el)`、`wait_gone(el)`；等不到抛 `UiaTimeout` |
| 窗口控制 | `uiapp.window.foreground / show / minimize / maximize / rect / title / close`，参数可以是 `Element` 或 `int` 句柄 |
| 长任务放线程 | `uiapp.worker.UiaWorker`、`com_runtime.ComWorker`、`live_access.live_worker()` |

模块一览（`spycore.uiapp` 下，全是无状态函数或 `Element` 方法，没有继承体系）：

| 模块 | 管什么 |
|---|---|
| `element` | `Element` 本体：属性、children/find、pattern、text、prime_subtree |
| `quick` | COM 套间、桌面根、顶层窗口名册、`warmup()` |
| `actions` | 动作分派（`apply`/`can_apply`）+ 现成动作常量 + `SetValue/Select/Toggle/Expand` 成品函数 |
| `locator` | 定位计划：`parse([('WindowControl', {'Name': 'x'}), ('Edit', {'searchDepth': 99})])` → `find_one/find_all/walk/diagnose`，参数名用老包风格驼峰（`Name`/`SubName`/`RegexName`/`foundIndex`/`Depth`/`searchDepth`） |
| `wait` | `wait_until / wait_exists / wait_gone`，等不到抛 `UiaTimeout` |
| `window` | 窗口级动作：`foreground / show / minimize / maximize / rect / title / close / hwnd_of` |
| `input` | 坐标与按键注入：`click / click_center / move_to / send_text / send_keys / send_vk`，`normalize(x, y)` 做 DPI 归一 |
| `props` | 16 个属性的 id 表、实时读 `live_value`、口径归一 `normalize`、缓存请求构造 `build_tree_cache_request` |
| `patterns` | PatternId ↔ 名字 ↔ comtypes 接口名 |
| `screen` | 虚拟屏边界、点命中判定、线程 DPI 感知的 pin/restore（`pin` 返回 token，`restore(token)` 还原） |
| `errors` | 异常族：`UiaStale / UiaTargetGone / UiaAccessDenied / UiaNotFound / UiaTimeout / UiaPatternUnsupported / UiaCancelled / UiaWrongThread`，都继承 `UiaError` |

> 判定「控件不支持」时抛 `UiaPatternUnsupported` / `ActionUnsupported`，**不是**返回 `None`。返回 `None` 只表示「没找到」（`pattern()`、`find_first()`）。
> 记事本的 `Edit` 就没有 TextPattern：`document_text()` 会抛 `UiaPatternUnsupported`，`text()` 会退到 Value/Name —— 这是设计，不是缺陷。


## 性能：库级对照（uiautomation 2.0.29）

同一台机器、空载、两栈各自独立进程、交错两轮取中位数，目标窗口 = 资源监视器（≈5500 节点）。

| 项 | spycore | uiautomation 2.0.29 | 比值 |
|---|---|---|---|
| 整树建树 + 逐节点属性 | **7.33 s / 5491 节点** | 20.93 s / 5425 节点 | **0.35×（快 2.9×）** |
| 冷启动 → 桌面 root | 55.3 ms | 56.2 ms | 0.98× |
| 按名找顶层窗口 | 6.56 ms | 5.70 ms | 1.15× |
| 全新窗口 + 首次枚举子级 | 10.25 ms | 10.16 ms | 1.01× |
| 同一元素重复枚举子级 | 3.95 ms | 3.30 ms | 1.20× |
| 单属性实时读 | 0.154 ms | 0.136 ms | 1.14× |
| 连续 100 次属性读 | 15.9 ms | 15.9 ms | 1.00× |
| 间隔 100 ms 的 10 次读 | 0.62 ms | 0.60 ms | 1.03× |

**测量前提（硬约束，不满足则数字无意义）**：

1. **机器空载**：先确认 `python.exe` 进程为 0、整机 CPU 稳定在低位；多任务并发跑时同一次调用会慢到 3 倍。
2. **窗口状态固定**：同一个窗口的可见范围、滚动位置、树的展开程度不同，节点数会翻倍。实测同一个 demo 目标，一次 5552 节点 / 6877 ms（1.24 ms/节点），另一次 10091 节点 / 48641 ms（4.82 ms/节点），差 4 倍与代码无关。
3. **比什么都要带节点数**：只给毫秒不给节点数的对比一律作废，优先看 ms/节点而不是总时长。
4. 两栈各自独立进程，交错多轮取中位数，避免预热与缓存态串味。

**改完代码先跑巡游**（`bench/api_tour.py`，进仓库但不进 wheel）：把对外暴露的 93 个符号按「用户会怎么用」真机跑一遍，期望 `FAIL 0`。它需要桌面会话（会开一次记事本、点几下、关窗），专抓「文档里写着、真机一炸」——0.2.5 的三个 bug 就是它抓出来的。

```powershell
python bench\api_tour.py
```

**怎么复跑**（对标脚本在源码树 `bench/bench_ab.py`，刻意不打进 wheel，避免把对标代码混进分发物）：

```powershell
cd D:\ControlCatcher
$env:PYTHONPATH='D:\ControlCatcher'; $env:PYTHONUTF8='1'
.\.venv\Scripts\python.exe bench\bench_ab.py --stack new --window 资源监视器 --out n.json
D:\DoubaoOut\venv-orig\Scripts\python.exe bench\bench_ab.py --stack old --window 资源监视器 --out o.json
```

**已知差异（不掩饰）**：单次枚举/单次属性读与老包互有胜负，比值落在 **0.89×~1.60×** 之间（同机同口径、独立第三方复跑：`S3 子级 1.14×`、`S5 单属性 1.04×`、`S6 连续 100 次 1.10×`、`S2 找窗口 1.22×`，自设场景里单属性读在任务管理器/Excel 上最差到 `1.50×~1.60×`）。拆到函数级后确认原因在 UIA 控件视图 provider 自己（`GetFirstChildElement` 2.4 ms/次、`GetNextSiblingElement` 1.03 ms/次，而本层的 `_alive()` / `Element()` 是 0.1~0.3 µs），不是本层开销。真正的价值在**批量**：建树快 1.7×~5.3×（记事本 1.7×、Excel 4.6×、任务管理器 5.3×、资源监视器 3.2×），节点越多差距越大。

**缓存口径别混**：`build_tree` 默认只缓存 7 个建树必需属性（`props.TREE_PROPERTY_IDS`）；`find_all(cached=True)` 缓存的是 16 个（`props.PROPERTY_IDS`）。用缓存元素读未进请求的属性会抛异常，这是有意的。反过来，**provider 整类拒绝缓存请求**时（实测资源监视器对 `Descendants + subtree cache` 回 `E_FAIL`）`find_all(cached=True)` 不会再抛 `UiaError`：它退回不带缓存的 `FindAll`，元素按实时模式返回（`is_cached=False`），并给一条 `RuntimeWarning`（每个 runtime 一次），提示你显式传 `cached=False` 可以省掉这次白跑。

**底层取值不做归一**：`props.live_value(raw, pid)` 原样返回 COM 类型（矩形是 `wintypes.RECT`、布尔是 `0/1`、没有 HWND 时是 `None` 而老包给 `0`）。要归一后的值用 `Element` 的属性，两套口径不要混用。

## 线程与 COM

UIA 的 COM 对象不能跨套间传。spycore 的约定：

- **并发采集前先 `quick.warmup()` 一次**（哪个线程都行）。没预热就 4 线程同时冷启动，实测 3/4 失败并抛裸 `COMError(-2147467259)`：首轮同时撞 comtypes 生成类型库 + 建 `CUIAutomation`。`0.2.1` 起 `Runtime.bind()` 内部有锁把首次绑定串行化，但**第一次**的初始化成本仍建议自己先付掉，别放进你的计时窗口。
- 每个线程自己 `thread_runtime()`（`quick.com_apartment()` 帮你建/销）；
- 跨线程只传**数据**（`LiveHit` / `TargetSeed` / dict），不传 `Element`；
- 复核、鼠标探测各走自己的常驻线程（`verify_worker()` / `live_worker()`），由 `ComWorker` 统一收口。

`Element` 现在带线程护栏（`0.2.3`）：创建时记住所属线程，越界使用时**第一次**给一条 `RuntimeWarning`（同一 runtime 只提醒一次），之后照旧可用——因为 COM 的隐式 marshaling 在多数 provider 上确实「碰巧能跑」，一刀切抛异常会把存量用法全打断。要把提醒变成硬错误，设环境变量 `SPYCORE_STRICT_THREAD=1`，越界直接抛 `UiaWrongThread`。护栏每次调用约 60 ns，不在热路上。

## 错误模型

```python
from spycore.uiapp.errors import UiaError, UiaStale, UiaNotFound, UiaPatternUnsupported
```

`classify(exc, op=...)` 把 comtypes 的 COMError 转成上面这些；`UiaStale` 表示元素已失效（重试无意义），`UiaPatternUnsupported` 表示控件不支持该 Pattern（不是失败）。

**关窗/杀进程后的语义（0.2.2 起）**：provider 对已死元素回的是 `E_ACCESSDENIED (0x80070005)`，和真 UIPI 拦截同一个 HRESULT。本层会在出错路径上再做一次反向探测（拿同一元素读 ProcessId）：读得到 → 真权限问题，报 `UiaAccessDenied`；读不到 → 元素已不可达，报 **`UiaStale`**。所以「拿 `UiaStale` 分支去重定位」现在能正常收到信号。代价只在出错时多一次跨进程读，正常读取不受影响。

## 不做什么（明确边界，省得对照老包挑刺）

`uiautomation 2.0.29` 是个 484 KB 单文件，顺手送了一整套 Win32 系统工具箱。spycore **不重写这些**，因为它们不是 UIA 层该管的事，各自都有做得更久的库：

| 不做 | 该用 |
|---|---|
| 截图 / GDI+ 位图 / 多帧截图 | `mss`、`Pillow.ImageGrab` |
| 剪贴板（文本 / HTML / 位图） | `pyperclip`、`win32clipboard` |
| 进程枚举 / 结束进程 / 提权 / 管理员判断 | `psutil`、`subprocess`、`ShellExecute` |
| 全局热键注册与等待 | `keyboard`、`pynput` |
| 底层输入注入（`SendInput` / `mouse_event` / 滚轮） | `pynput`、`pyautogui`；本包只保留点击与按键（`uiapp.input`） |
| MSAA / `Accessible*` 桥 | 真需要时自己 `QueryInterface` 到 `IAccessible` |
| 全量 Pattern 友好包装（表格 / 电子表格 / 拖放等 22 个） | 用 `el.pattern(pid)` 拿裸接口，id 见 `patterns.ALL_PATTERN_IDS` |

**这么定的理由**：包体积和多一个二进制依赖，都是「别人装不上」的直接原因；上面这些一旦重写，就等于把老包再写一遍——和「简洁、无兼容包袱」冲突。

## 许可

Apache License 2.0，见仓库根目录 `LICENSE`。Copyright 2026 MeSeanLi。

可以商用、改、闭源再分发；再分发时保留许可与版权声明、标注改过的文件。许可**明示授予专利许可**（第 3 条），也**不授予商标权**（第 6 条）——别用 `spycore` 当你自己产品的名字。

## 版本

- `0.2.6`：仓库收进 `bench/api_tour.py`（公开 API 巡游，93 个符号真机跑一遍，当前 FAIL 0），改完代码先跑它再发版；README 补该脚本用法。
- `0.2.5`：`pattern()` 把「值为 NULL 的指针对象」也当成「不支持该模式」（记事本 `Edit` 对 TextPattern 就是回 NULL 指针，原先漏出去后 `text()` 抛 `AttributeError: POINTER(IUnknown) has no attribute DocumentRange`）；`text()` 的 Value 分支改用 comtypes 真正的 getter `CurrentValue`（原先读 `pattern.Value` 100% 抛 `UiaError [text] value`）；`actions` 公开 `INVOKE/CLICK/EXPAND/SET_VALUE` 等现成动作常量与 `action()` 工厂，外部用户不再需要自己造动作类；README 补「模块一览」。
- `0.2.4`：`find_all`/`find_first` 在 provider 拒绝缓存请求（`E_FAIL 0x80004005` / `E_INVALIDARG 0x80070057`）时**降级为实时查询**而不是抛 `UiaError`，元素 `is_cached=False`，并给一条「provider 拒绝了缓存请求」的 `RuntimeWarning`（每 runtime 一次）。实测资源监视器 `find_all(Descendants, cached=True)`：修前抛错，修后 5800 节点正常返回、只提醒一次。
- `0.2.3`：`Element` 加**线程护栏**——创建时记线程，跨线程使用首次给 `RuntimeWarning`（每个 runtime 一次），设 `SPYCORE_STRICT_THREAD=1` 改抛 `UiaWrongThread`（新增异常，已进 `spycore.uiapp.__all__`）；护栏立在 `raw`/`_read_live`/`prime_subtree`/`_condition`/`pattern`/`children`/`raw_children`/`document_text`/`text` 九个入口。真机同线程读 0.118 ms/次，护栏不在热路上。
- `0.2.2`：关窗/杀进程后的 `E_ACCESSDENIED` 不再一律报 `UiaAccessDenied`——出错路径补一次反向探测（读同一元素的 ProcessId），读不到就判 **`UiaStale`**；真 UIPI 拦截仍是 `UiaAccessDenied`。`name`/`rect`/`children()`/`find_first` 四条路径均真机实测覆盖，单属性读 A/B 仍为老包 1.05×。
- `0.2.1`：`Element.pattern()` 默认把 `GetCurrentPattern` 交回的裸 `POINTER(IUnknown)` **QI 到强类型接口**（`IUIAutomationWindowPattern` 等，`typed=False` 可关）——0.1.0 的成品动作全栽在 `AttributeError` 上就是这一步；`Requires-Dist` 补 `psutil>=5.9`（`session.tree(crash_watch>0)` 依赖它）；`Runtime.bind()` 首次绑定加锁；新增 `quick.warmup()`；`bench` 属性标签按权威 `PropertyId` 逐条订正。
- `0.2.0`：修 `Window/ScrollItem` PatternId 对调（10009/10017）、新增文本与成品动作/等待/窗口工具、删占位 URL。
