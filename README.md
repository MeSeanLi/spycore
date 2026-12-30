# spycore

[![license](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE) [![python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml) [![status](https://img.shields.io/badge/status-beta-orange.svg)](#版本)

[English](README.en.md) | 中文（本文，完整参考：每个模块、每处测量陷阱、全部历史）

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

> 状态：`1.1.0`，API 已冻结（全包扫描，29 个模块 / 241 个公开名字）。第一个消费者是桌面控件侦察工具 GlobalControlSpy。变更见文末「版本」。

## 安装

**当前未上传 PyPI**，从 Release 里的轮子装：

```powershell
# 直接装 GitHub Release 上的轮子
pip install https://github.com/MeSeanLi/spycore/releases/download/v0.7.0/spycore-0.7.0-py3-none-any.whl

# 或先下载再离线装（comtypes / psutil 需能装得上或已预装）
pip install spycore-0.7.0-py3-none-any.whl
```

从源码装（本仓库即发布仓库，只安装 `spycore` 包）：`pip install .`

要求：Windows 10/11、Python ≥ 3.10、`comtypes ≥ 1.4`、`psutil ≥ 5.9`（0.2.32 起轮子里带 UIA 类型库，首次使用不再现场生成）。注意 Python 3.14 的 venv 默认不带 `setuptools`，从源码装/打轮子请用另有 setuptools 的解释器。

## 从 `uiautomation` 迁过来

最常用的那批 API 逐条对着写好了：见 **[`MIGRATION.md`](MIGRATION.md)**（文档里出现的每个
符号都有测试校验真实存在，写错就红）。一句话对照：

| 老包 | spycore |
|---|---|
| `auto.WindowControl(Name='x')` | `quick.window('x')` |
| `ctrl.Click()` / `ctrl.SetValue('x')` | `actions.click(ctrl)` / `actions.set_value(ctrl, 'x')` |
| `win.Control(Name='x', searchDepth=1)` | `win.find_first(name='x', depth=1)` |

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

## 直接能跑的示例（`examples/`）

九个示例，**每一个都能当场执行**，缺环境的会打印 `SKIP` 再退 0（不算失败）。
门禁 `tests/test_examples_run.py` 每次都真跑一遍——示例腐烂得比代码快，不跑就会变成谎话。

```powershell
python examples\01_hello_uia.py
```

| 文件 | 教你什么 | 依赖 |
|---|---|---|
| `01_hello_uia.py` | 最小自检：`warmup()` + 读桌面根 | 无 |
| `02_top_windows.py` | 40 ms 看清桌面上有哪些顶层窗口（纯数据） | 无 |
| `03_find_window.py` | 按标题拿**元素**，读矩形/子级/可点中心 | 无 |
| `04_walk_tree.py` | 整树快照 `build_tree` → 纯数据树，可跨线程 | 无 |
| `05_actions.py` | 动作层：能走 Pattern 就走，不行才退坐标点击 | `bench\action_target.ps1` |
| `06_wait.py` | 等待原语；注意 `wait_until` 返回**判定结果**、`wait_change/wait_value` 返回秒数 | 无 |
| `07_events.py` | 事件：先 `prewarm()` 付掉首注册开销，再 `listen_nowait` | 无 |
| `08_capture_template.py` | 截图 + 按图找点，用「自匹配」（命中必须是 1.0 分）自校验 | 无 |
| `09_point_probe.py` | 屏幕点 → 元素；顺带打印每块屏 DPI 与虚拟屏 | 无 |
| `10_diag.py` | 降级自暴露：这一段里哪条快路没走成 | 无 |
| `demo.py`（`pkg/examples/`） | 老示例：找个窗口、建树、打印后代 | 窗口标题存在 |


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
| 判两个元素是不是同一个 | `el.same(other)`（走 `CompareElements`，不比 RuntimeId；`other=None` 直接 `False`；任一方已失效抛 `UiaStale`，不返回 `False`——0.2.15 起异常统一翻译，不再漏裸 `COMError`） |
| 拿「能点的那一点」 | `el.clickable_point()` → `(x, y)`；provider 说「没有可点位置」时返回 `None`，**不返回 `(0, 0)`**（含 comtypes 把失败摊成裸 `POINT(0,0)` 的那种形状，0.2.15 起也按拿不到处理） |
| 从坐标/句柄/焦点拿元素 | `quick.element_from_point(x, y)`、`quick.element_from_handle(hwnd)`、`quick.element_from_cursor()`、`quick.focused_element()` —— 返回**活的** `Element`，契约同 `root_element()`：必须在本线程 COM 上下文里用；**句柄/焦点拿不到时返回 `None`**，不抛（判据 `errors.is_element_gone`：`0x80040201` 元素不可用、`0x80070490` 句柄无效、`0x800706BA`/`0x80010108` 目标已退出）；权限（`0x80070005`）与参数错（`0x80070057`）照抛翻译后的 `UiaError`。注意 `0x80040201` 才是 `UiaStale`，`0x80040202` 是 `UiaError`——见 `clickable_point` 那行 |
| 按标题拿窗口元素 | `quick.window('资源监视器')` → 活 `Element`，没有返回 `None`。0.2.19 起先走 Win32 句柄快路（`FindWindowW` + `ElementFromHandle`，实测 **1.3~1.8 ms**），句柄查不到才退回 `FindFirst(Children)`（作者机 10.6 ms、复核机 27.4 ms）；别为了拿窗口用 `top_level()` 枚举整个桌面（870 ms）。**失效/找不到回 `None`，权限与参数错照抛** |
| 只想要窗口数据 | `quick.find_top_window(title)` → `{type,name,aid,class_name,runtime_id,hwnd}`（0.2.24 起带 `hwnd`）；`quick.find_top_window(title, as_element=True)` 直接给活元素，与 `quick.window` 同一个东西 —— 两个入口只是「要数据还是要元素」的差别 |
| 只要数据不要对象（任意线程） | `quick.peek_at_point(x, y)`、`quick.peek_at_cursor()` —— 自带 `com_apartment()`，返回 `{type,name,aid,class_name,runtime_id}`，失败 `None`、绝不抛 |
| 元素压成纯数据 | `quick.identify(el)` → 上面那个 dict（`top_level()` / `find_top_window()` 内部也复用它） |
| 读文本 | `el.text()`（Text 正文 → Value → Name）、`el.document_text()`（只要 Text 正文，没有就抛 `UiaPatternUnsupported`） |
| 动作（通用） | `uiapp.actions.apply(el, action)`；动作对象可以直接用现成常量 `actions.INVOKE / CLICK / DOUBLE_CLICK / RIGHT_CLICK / SET_FOCUS / EXISTS / EXPAND / COLLAPSE / TOGGLE / SELECT / SET_VALUE`，或用 `actions.action(name, pattern=, member=, args=)` 自造。`can_apply(el, action)` 只问不动（界面灰按钮用） |
| 动作（成品） | `actions.select / toggle / expand / collapse / set_value(el, 'x') / get_value / close_window`，另有 `is_selected / toggle_state / expand_state` |
| 动作可带校验（1.1.0） | `actions.click(el, verify='none'|'alive'|'identity')`；`identity` 动作后比对身份并抛 `UiaStale`，代价见「版本」1.1.0 表 |
| 只带回身份五项（1.1.0） | `win.find_all(cached=True, fields=props.IDENTITY_FIELD_KEYS)`；`fields=None` 与旧版逐字一致 |
| 与 Win32 对账（1.1.0） | `quick.rect_cross_check(el)`、`quick.win32_rect(hwnd)` / `win32_class_name` / `win32_process_id`；不一致记 `diag` 但仍返回 UIA 值 |
| 等待 | `uiapp.wait.wait_until(pred, timeout=5)`、`wait_exists(el)`、`wait_gone(el)`；等不到抛 `UiaTimeout` |
| 窗口控制 | `uiapp.window.foreground / show / minimize / maximize / rect / title / close`，参数可以是 `Element` 或 `int` 句柄 |
| 长任务放线程 | `uiapp.worker.UiaWorker`、`com_runtime.ComWorker`、`live_access.live_worker()` |

模块一览（`spycore.uiapp` 下，全是无状态函数或 `Element` 方法，没有继承体系）：

| 模块 | 管什么 |
|---|---|
| `element` | `Element` 本体：属性、children/find、pattern、text、prime_subtree |
| `quick` | COM 套间、桌面根、顶层窗口名册、`window(title)`（按标题拿活元素）、`warmup()` |
| `actions` | 动作分派（`apply`/`can_apply`）+ 现成动作常量 + `SetValue/Select/Toggle/Expand` 成品函数 |
| `locator` | 定位计划：`parse([('WindowControl', {'Name': 'x'}), ('Edit', {'searchDepth': 99})])` → `find_one/find_all/walk/diagnose`，参数名用老包风格驼峰（`Name`/`SubName`/`RegexName`/`foundIndex`/`Depth`/`searchDepth`）。`find_one(parent, name='BTN', sub_name=..., regex_name=..., found_index=2, depth=1)` 也可以不写计划直接给条件（0.2.24，老包 `SearchControl` 的对应物；`sub_name`/`regex_name`/`found_index!=1` 都是本地过滤，不是 provider 原生下推）。`searchDepth=N` 是**半径**（1..N 层，先序），`0`/省略/`>=UNBOUNDED` 视为不限；**`find_one` 按 `foundIndex` 取第 N 个（收够即停），`find_all` 收深度窗口内全部（`foundIndex` 不参与早停）**，这条分工 0.2.16 才补齐（以前限深 `find_all` 只回 1 条） |
| `wait` | `wait_until / wait_exists / wait_gone`，等不到抛 `UiaTimeout` |
| `window` | 窗口级动作：`foreground / show / minimize / maximize / rect / title / close / hwnd_of` |
| `input` | 坐标与按键注入：`click / click_center / move_to / send_text / send_keys / send_vk`，`normalize(x, y)` 做 DPI 归一 |
| `props` | 16 个属性的 id 表、实时读 `live_value`、口径归一 `normalize`、缓存请求构造 `build_tree_cache_request` |
| `patterns` | PatternId ↔ 名字 ↔ comtypes 接口名 |
| `screen` | 虚拟屏边界、点命中判定、线程 DPI 感知的 pin/restore（`pin` 返回 token，`restore(token)` 还原） |
| `errors` | 异常族：`UiaStale / UiaTargetGone / UiaAccessDenied / UiaNotFound / UiaTimeout / UiaPatternUnsupported / UiaCancelled / UiaWrongThread`，都继承 `UiaError` |

> 判定「控件不支持」时抛 `UiaPatternUnsupported` / `ActionUnsupported`，**不是**返回 `None`。返回 `None` 只表示「没找到」（`pattern()`、`find_first()`）。
> **`find_first` 的 `None` 有两种来源**：provider 真的没命中，或 provider 瞬时回了
> NULL（comtypes 抛 `ValueError('NULL COM pointer access')`）。两者在 `FindFirst` 这一层
> 无法区分——WinForms 上未命中本来就回 NULL，对「没找到」也重试会让所有正常否定查找
> 白问三趟。所以：**`find_all` 对 NULL 重试到第 3 次并抛 `UiaError`；`find_first` 保持
> 一发式、NULL → `None`**。要区分「确实不存在」和「provider 状态不稳」，请用
> `find_all(...)` 判空（它会如实报错），或自己 `find_first` 再确认一次。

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

### 0.4.0：两档负载下的 10 项全表（当前发版门槛）

上面两张表是历史口径，机器一忙数字就飘。0.4.0 起把门槛改成**同一窗口内的比值**，并且明确承认这台机器测不出「空载」：

- 工具：`bench/api_ab_sameproc.py`，同**一个**进程里两栈逐次交替，15 轮 × 40 次，每轮翻转先后顺序，取中位数。
- 目标窗口：资源监视器（≈5500 节点），10 个项目固定不变。
- 两档：**背景档**（20 次采样的忙率中位 58%）、**带载档**（3 个忙循环打满，忙率中位 100%）。
- 为什么没有「空载档」：这台机器常年多 AI 会话并存，20 次采样中位忙率 55.5%，空载做不到。所以**只看比值，绝对值不当基线**；两档比值一致才说明结论抗负载。

| 项 | 背景档 new / old | 比值 | 带载档 new / old | 比值 |
|---|---|---|---|---|
| `from_point`（屏幕点找元素） | 2.844 / 2.938 ms | 0.97× | 1.755 / 1.827 ms | 0.96× |
| `focused`（取焦点元素） | 1.199 / 1.433 ms | **0.84×** | 0.920 / 1.100 ms | **0.84×** |
| `clickable`（取可点中心） | 7.188 / 7.198 ms | 1.00× | 5.374 / 5.351 ms | 1.00× |
| `same`（同元素判定） | 0.188 / 0.183 ms | 1.02× | 0.189 / 0.183 ms | 1.03× |
| `children`（枚举子级） | 4.686 / 4.635 ms | 1.01× | 3.182 / 3.052 ms | 1.04× |
| `children16`（子级 + 逐项 16 属性） | 5.653 / 7.261 ms | **0.78×** | 3.960 / 5.357 ms | **0.74×** |
| `rect`（读矩形） | 0.131 / 0.129 ms | 1.01× | 0.110 / 0.109 ms | 1.01× |
| `name`（读名字） | 0.148 / 0.144 ms | 1.03× | 0.116 / 0.115 ms | 1.01× |
| `control_type`（读控件类型） | 0.140 / 0.137 ms | 1.02× | 0.113 / 0.110 ms | 1.03× |
| `find_first_name`（后代按名找第一个） | 3.219 / 3.192 ms | 1.01× | 2.173 / 2.215 ms | 0.98× |

判级（两档一致）：**领先 2 项**（`focused` 0.84×、`children16` 0.74~0.78×）、**持平 8 项**（0.96~1.04×，落在轮间漂移内）、**落后 0 项**。

复跑：

```powershell
# 背景档
D:\ControlCatcher\.venv\Scripts\python.exe bench\api_ab_sameproc.py --rounds 15 --iters 40 --out D:\DoubaoOut\ab_bg.json
# 带载档：先起 3 个忙循环（D:\DoubaoOut\_loadgen.py），再跑同一条命令
```

`rect` 是 0.4.0 里唯一真落后过的一项（1.10×）。三处修掉：`ctypes` 的 argtypes 从每次调用改到 import 时配一次；「线程是否已 per-monitor v2」按线程缓存；再加**全屏 96 DPI 快路**——所有显示器都是 96 时系统根本不虚拟化坐标，钉上下文纯属白花钱，这一条把每次读的两次 P/Invoke 降到一次浮点比较（实测快路开销 0.17~0.20 µs，首次扫描 134 µs，2 秒 TTL）。

### 0.5.0：启动延迟（两档，交替 5 轮取中位）

单次调用已经持平以后，剩下真正会被用户感知的是「脚本刚起、第一下就有反应」——这一版专门啃这一段。

| 段 | spycore | uiautomation 2.0.29 | 比值 |
|---|---|---|---|
| import（到 `quick` 可用） | **95.7 ms** | 113.5 ms | **0.84×** |
| warmup（建 IUIAutomation + 桌面根） | 49.8 ms | 0（老包没有这一段，代价挪到第一次找窗） | — |
| 按名找顶层窗口 | **4.4 ms** | 57.9 ms | **0.08×** |
| 找控件 | 4 ms | 4.6 ms | 0.87× |
| **栈内合计** | **200.8 ms** | **219.4 ms** | **0.92×** |
| 整进程墙钟（体感） | 329 ms | 344 ms | 0.96× |

拆开看就三笔，全部在 0.5.0 里落地：

1. **类型库编译结果落盘缓存**（`typelib._cache_*`）。我们这条自定义加载链不经过标准 `import`，所以标准 `__pycache__` 从来没用上，每个新进程都要 `read_text` + 打补丁 + `compile()` 三十万字符（实测 86 ms）。现在按「源码 mtime + 大小 + 声明版本 + comtypes major.minor + py 版本」做键，命中直接 `marshal.loads` 执行，warmup 从 100~146 ms 降到 **44~49 ms**。缓存写坏、版本不符、目录不可写一律静默回退重编译（**错用比没有更糟**，所以三条失效条件都配了单测）。
2. **顶层再导出改 PEP 562 懒取**。原先 `import spycore` 就 `from .live_access import ...` 把整个 uiapp/uiapi 栈拖进来，实测 220 ms；改后 `import spycore` 只要 12 ms，`ComWorker` / `live_worker` 这些名字第一次访问才导入，`__all__`、`from spycore import X`、`dir(spycore)` 全不变。
3. **绑定走 `comtypes.CoCreateInstance` 快路**。`comtypes.client` 一导入就拉起 `_generate` / `_code_cache` / `tools.codegenerator`（48 ms），而类型库已经在包里时这一串全白付；快路失败自动退回 `comtypes.client.CreateObject`，行为不变。

口径说明：老包没有 `warmup()` 这个入口，它把「建 IUIAutomation」算在第一次 `Exists` 里（那 54~58 ms），所以**比总额而不是比某一段**才公平——总额 0.92×（首轮报数 0.95×，两轮之间老包飘 ±5%，我们两轮都在 200~201 ms）。`quick.warmup()` 仍是可选预投资：并发前显式付掉这笔钱，别让它落进你的计时窗口。

复跑：

```powershell
D:\ControlCatcher\.venv\Scripts\python.exe bench\startup_latency.py --stack new --out D:\DoubaoOut\start_new.json
D:\DoubaoOut\venv-orig\Scripts\python.exe bench\startup_latency.py --stack old --out D:\DoubaoOut\start_old.json
# 加 --no-warmup 可量「库最短路径」（不主动预热，代价前移到找窗）
```



上面那张表是「整条用法链」的口径。要回答「**每个常用调用**到底谁快」，用 `bench/api_ab.py`：两栈各自独立进程、同目标窗口（资源监视器）、同迭代次数、3 轮取中位数。单次调用受 provider 影响大，**看比值不看绝对值**。

| 场景 | spycore | uiautomation 2.0.29 | 新/老 |
|---|---|---|---|
| 取桌面 root | **0.0003 ms** | 0.0655 ms | **0.00×（缓存，约 200×）** |
| 取 WindowPattern | **0.0004 ms** | 0.1366 ms | **0.00×（缓存，约 300×）** |
| 读展开状态（ExpandCollapse） | **0.097 ms** | 0.251 ms | **0.39×** |
| 读滚动位置（Scroll） | **0.208 ms** | 0.413 ms | **0.50×** |
| 读勾选状态（Toggle） | **0.262 ms** | 0.630 ms | **0.42×** |
| 读编辑框文本（记事本 Edit） | **0.264 ms** | 0.342 ms | **0.77×** |
| 后代里按名找一个 | **39.4 ms** | 52.0 ms | **0.76×** |
| 整树（含逐节点读属性） | **5.18 s / 4620 节点** | 8.05 s / 4590 节点 | **0.64×（每节点 1120 µs vs 1753 µs）** |
| 桌面里按名找顶层窗口 | 6.35 ms | 6.00 ms | 1.06× |
| 取窗口直接子级 | 3.31 ms | 3.46 ms | 0.96× |
| 子级 + 读全部 name | 3.64 ms | 3.54 ms | 1.03× |
| 子级里按 name 找一个 | 2.06 ms | 1.89 ms | 1.09× |
| 单属性 name 实时读 | 0.132 ms | 0.129 ms | 1.02× |
| 单属性 rect 实时读 | 0.124 ms | 0.112 ms | 1.10× |
| 单属性 control_type 实时读 | 0.116 ms | 0.117 ms | 0.99× |
| 16 个属性各读一次 | 2.06 ms | 1.82 ms | 1.13× |
| 桌面子级名册（读 12 个 name） | 56.3 ms | 48.5 ms | 1.16× |

怎么读这张表：

- **我们赢的地方都是「少跑一趟 COM」**：桌面根与 Pattern 按元素缓存（老包每次都重新 `GetRootElement` / `GetCurrentPattern`），于是所有「读状态、做动作」的路径从 2 趟往返变 1 趟（上表三条 `pat_*` 就是同一个控件反复读状态，2.0×~2.7×）。文本走 Value 分支时同样只剩 1 趟。
- **单属性实时读是 provider 地板，谁都超不过**：`raw.CurrentName` 本机就是 0.12 ms 量级，老包 0.129 / 我们 0.132，差值在噪声内。想快只有「别实时读」——用 `find_all(cached=True)` 或 `build_tree` 的缓存元素。
- **`top_names` 那 1.16× 是自己在多干活**：`find_all(cached=True)` 会顺带把 22 个子级 × 16 个属性缓存回来（+10 ms），之后读属性是纯本地。只想要名册就传 `cached=False`：实测 45.4 ms vs 老包 46.4 ms，持平。
- 整树那行两个栈的节点数不同（4620 vs 4590）是 provider 视图差异，**比的是 ms/节点**。

### 0.2.13 起：探针类 API 的「同进程交替」口径

上表那一套是**跨进程**口径（新栈一个进程、老包一个进程，各自跑完再比），它贴近真实使用，但**可能**掺进两件与库无关的东西：**COM 套间类型**（两个包各自 `CoInitializeEx` 的套间不一定一样；只有分处不同套间时，跨进程调用才要过代理）和**进程漂移**（跑完一边再跑另一边，中间隔了秒级）。单次调用只有 1~6 ms 时，这两项噪声足以把「持平」抬成「慢」。

**前提条件，不是普适结论**（0.2.15 更正）：第三方独立复核在干净 venv 里用 `CoGetApartmentType` 量到两栈都在 `APTTYPE_MAINSTA(3)`，8 组跨进程比值最大只有 **1.071×**，`focused` 跨进程反而更快（0.82 → 0.80）——套间与进程噪声**没有**出现。要复现「跨进程被抬慢」至少需要同时满足：两栈套间类型不同（或一侧 STA、一侧 MTA），且被测调用本身短到 1~6 ms。条件不满足时，两种口径结论一致。

0.2.13 补的这批探针（点位/句柄/焦点/判等/可点）**在我这台机器上**确实撞上了：跨进程口径先比出 `from_point` 1.32×、`clickable` 1.23×，换 `bench/api_ab_sameproc.py` 同进程逐次交替后成 0.96× / 1.01×。这是本机当时的口径差值记录，不要当成跨机器的规律。把这批件逐层拆开看，封装成本也确实可以忽略：`Element` 空包构造 **0.0007 ms**，`quick.element_from_point` 相对裸 `ElementFromPoint` 只多 **0.08 ms**（一次 `tagPOINT` + 一次包装）。

同进程交替、资源监视器窗口、逐次交替 30 次 × 8 轮取轮中位（三次独立复跑，比值波动区间一并给出）：

| 场景 | spycore | uiautomation 2.0.29 | 新/老 |
|---|---|---|---|
| `element_from_point(x, y)` / `ControlFromPoint` | **1.76 ms** | 1.86 ms | **0.95×**（复跑 0.95~0.96） |
| `focused_element()` / `GetFocusedControl` | **0.93 ms** | 1.09 ms | **0.85×**（复跑 0.83~0.85） |
| `clickable_point()` / `GetClickablePoint` | 5.33 ms | 5.36 ms | 0.99×（复跑 0.99~1.01） |
| `same(other)` / `ControlsAreSame` | 0.180 ms | 0.181 ms | 0.99×（复跑 0.99~1.02） |

两项都快在「不建 `Control` 对象」：老包 `ControlFromPoint` / `GetFocusedControl` 每调一次都要 `CreateControlFromElement` 现造一个带 `ControlType` 分派的对象树节点；本层只是把裸接口包进 `Element`（0.0007 ms），坐标点按需才读属性。`clickable_point` 与 `same` 是一次纯 COM 往返，谁都省不掉，持平就是上限。

一个刻意的行为差异：**屏外坐标返回 `None`**（先过 `screen.contains_point`，0.007 ms）。UIA 对屏外点会回**主屏桌面根**，老包照单全收——`ControlFromPoint(-1, -1)` 给你桌面根，再拿它去判等/判级就是假命中。首次调用还会带上一次性成本（会话模块 import 约 17 ms + provider 冷启动），稳态 1.76 ms；计时前先用 `quick.warmup()`。

### 0.2.18 起：常用读取类也进同一张表

`bench/api_ab_sameproc.py` 的场景表从 4 项扩到 **10 项**，把「拿子级 / 读单个属性 /
按名字找」这些日常最常调的路径也纳入同进程交替。资源监视器窗口，逐次交替 20 次 × 5 轮：

| 场景 | spycore | uiautomation 2.0.29 | 新/老 |
|---|---|---|---|
| `children()` / `GetChildren()` | 4.50 ms | 4.07 ms | 1.10× |
| `children(cached=True)` / `GetChildren()` + 读 16 个属性 | **5.75 ms** | 7.50 ms | **0.77×** |
| `find_first(name=...)` / `Control(Name=).Exists(0)` | 3.02 ms | 2.92 ms | 1.03× |
| `el.rect` / `BoundingRectangle` | 0.130 ms | 0.119 ms | 1.09× |
| `el.name` / `Name` | 0.129 ms | 0.112 ms | 1.16× |
| `el.control_type` / `ControlType` | 0.108 ms | 0.103 ms | 1.04× |

结论直说：**单次调用（一次属性读、一次 `FindFirst`）两边都在等 provider，谁都省不掉**，
比值落在 1.0 上下就是上限；0.02 ms 级的差值属于轮间漂移（这批实测 8~28%），不要当性能差。
真拉开距离的是**批量**：`children(cached=True)` 用一次 `FindAllBuildCache` 把每个子级的
16 个属性一起带回来，对照老包「`GetChildren` 再逐个读 16 属性」是 **0.77×**；整树建树按
ms/节点算 **0.56×**（见上面那张跨进程表）。

`find_all` 没有对等件可放：老包 2.0.29 的 `Control` / `WindowControl` 上 `dir()` 里
**没有任何 `Find*` 方法**，「找全部」当年只能自己递归 `GetChildren`。

#### 测量陷阱：老包的 `Control(Name=)` 当场不搜索

`uiautomation 2.0.29` 的 `Control()` / `ButtonControl()` 这些**只构造惰性对象**，当场不做
任何搜索（实测 **1.3 µs**，命中与不命中一样快）；真搜索发生在第一次碰 `.Exists()`、读属性
或访问 `.Element` 时（`Refind()` → `FindControl()` 逐节点比对）。

直接拿它计时会得出「老包按名字找只花 0.009 ms、spycore 慢 285 倍」这种假结论——本版就踩过
一次。上表的 `find_first_name` 因此两边都逼到真搜：spycore 走 `find_first`（一次
`FindFirst`），老包用 `Exists(0)` 强制 `Refind`。

**口径还要对齐搜索范围（`0.8.1` 补）**：老包的 `Exists(0)` 只搜**一层子节点**
（`searchDepth=1`），而 `Element.find_first` 的默认 `depth=None` 是**整个子树**。两者直接
相除会得出 1.408× 这种「落后」，但那不是同一件事——同一范围（都只搜一层）复测是
**1.068×**（独立复核在 0.7.0 与 0.8.0 上各量过一次，结论一致，属搜索范围不对等而非退化）。
要严格贴身比，就把 `find_first(..., depth=1)` 和老包的 `Exists(0)` 放在一起量。

反过来，迁移时也别照抄 `c = Control(Name=...); if c: ...` 这种写法：**老包那句 `if c` 永远
为真**（惰性对象非空），必须 `if c.Exists(0)`。spycore 的 `find_first` 直接返回
`Element | None`，没有这个坑。

复跑（需要一个能同时 import 两边的解释器，源码树走 `PYTHONPATH`，这样测的是当前改动而不是已发布轮子）：

```powershell
pip install uiautomation==2.0.29
$env:PYTHONPATH = 'D:\ControlCatcher'
python bench\api_ab_sameproc.py --rounds 8 --out D:\DoubaoOut\ab_sameproc.json
```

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

逐 API 对表（上面小节那张表的数据源，17 个场景）：

```powershell
.\.venv\Scripts\python.exe bench\api_ab.py --stack new --rounds 3 --out new.json
D:\DoubaoOut\venv-orig\Scripts\python.exe bench\api_ab.py --stack old --rounds 3 --out old.json
```

两个坑都踩过了，脚本里已处理，自己写对标时注意：老包 `Control(...)` **构造时并不搜索**，必须 `Exists(0, 0)` 才算真干过活，否则会量出 0.002 ms 的假数；老包 `WalkControl` 在本机返回 0 个节点（空实现），整树只能按「递归 `GetChildren()` + 读 `Name`」这条它真正在用的路径比。

**已知差异（不掩饰）**：单次枚举/单次属性读与老包互有胜负，比值落在 **0.89×~1.60×** 之间（同机同口径、独立第三方复跑：`S3 子级 1.14×`、`S5 单属性 1.04×`、`S6 连续 100 次 1.10×`、`S2 找窗口 1.22×`，自设场景里单属性读在任务管理器/Excel 上最差到 `1.50×~1.60×`）。拆到函数级后确认原因在 UIA 控件视图 provider 自己（`GetFirstChildElement` 2.4 ms/次、`GetNextSiblingElement` 1.03 ms/次，而本层的 `_alive()` / `Element()` 是 0.1~0.3 µs），不是本层开销。真正的价值在**批量**：建树快 1.7×~5.3×（记事本 1.7×、Excel 4.6×、任务管理器 5.3×、资源监视器 3.2×），节点越多差距越大。

**缓存口径别混**：`build_tree` 默认只缓存 7 个建树必需属性（`props.TREE_PROPERTY_IDS`）；`find_all(cached=True)` 缓存的是 16 个（`props.PROPERTY_IDS`）。用缓存元素读未进请求的属性会抛异常，这是有意的。反过来，**provider 整类拒绝缓存请求**时（实测资源监视器对 `Descendants + subtree cache` 回 `E_FAIL`）`find_all(cached=True)` 不会再抛 `UiaError`：它退回不带缓存的 `FindAll`，元素按实时模式返回（`is_cached=False`），并给一条 `RuntimeWarning`（每个 runtime 一次），提示你显式传 `cached=False` 可以省掉这次白跑。

**底层取值不做归一**：`props.live_value(raw, pid)` 原样返回 COM 类型（矩形是 `wintypes.RECT`、布尔是 `0/1`、没有 HWND 时是 `None` 而老包给 `0`）。要归一后的值用 `Element` 的属性，两套口径不要混用。

## 动作层：点一下到看见结果

上面两张表量的是「看」（建树、读属性）。真正用 UIA 干活还有「动」：`Invoke`、`Toggle`、`SetValue`、鼠标点击。这一层有个别处看不到的坑——**UIA 的动作是异步的**，`Invoke()` 返回时界面还没变，所以「点一下用了多久」必须分两个数：动作调用本身多久返回，以及从调用到**在界面上看见结果**多久。

靶子是 `bench/action_target.ps1`（WinForms 小窗，控件都是真 UIA 元素，点一次计数 +1，便于验证生效），脚本 `bench/action_latency.py`，同机空载、3 轮取中位、20 次迭代：

| 场景（合计 = 调用 + 等到看见） | spycore | 老包 `waitTime=0` | 新/老 | 老包开箱 | 新/老 |
|---|---|---|---|---|---|
| `Invoke` 调用本身（连续） | **0.79 ms** | 1.09 ms | **0.72×** | 503 ms | **0.002×** |
| `Invoke` 一次 → 计数 +1 | **2.46 ms** | 2.87 ms | **0.86×** | 503.5 ms | **0.005×** |
| `Invoke`（间隔 100 ms） | 2.86 ms | 2.87 ms | 1.00× | 503.9 ms | 0.006× |
| `Toggle` 一次 → 状态翻转 | 2.98 ms | 2.73 ms | 1.09× | 504.5 ms | 0.006× |
| `SetValue` 一次 → 读回一致 | **2.98 ms** | 3.51 ms | **0.85×** | 503.4 ms | 0.006× |
| `Toggle` 后立刻读状态 | **2.54 ms** | 2.86 ms | **0.89×** | 504.3 ms | 0.005× |
| 鼠标真实点击 → 计数 +1 | **2.69 ms** | **115 ms** | **0.02×** | 616 ms | 0.004× |

两件事要分开说清：

1. **老包开箱那 500 ms 不是 COM 慢，是它自己睡的**。`uiautomation` 的每个动作末尾都有一句 `time.sleep(waitTime)`，`waitTime` 默认 `OPERATION_WAIT_TIME = 0.5`（`InvokePattern.Invoke`、`TogglePattern.Toggle`、`ValuePattern.SetValue`、`Control.Click` 全都有）。界面 2 ms 就变完了，它照样睡到 500 ms。传 `waitTime=0` 拿掉这个睡眠，才是「老包的极限」——所以上表把两个口径都列出来，不拿 500 ms 说事。
2. **去掉睡眠后两栈基本持平（0.72×~1.09×）**，赢的地方还是「少跑一句 COM」：`Invoke` 调用 0.72×、`SetValue` 0.85×、`Toggle` 后立刻读 0.89×；`Toggle` 那 1.09× 在噪声区（逐轮 2.30/4.49/2.97 vs 2.89/2.73/2.73，区间重叠）。

**0.4.0 复测（背景档，老包一律关等待，同一台机器同一天）**：

| 场景 | spycore | 老包 `waitTime=0` | 新/老 |
|---|---|---|---|
| `Invoke` 调用本身（连续 20 次） | 0.431 ms | 0.651 ms | **0.66×** |
| `Invoke` 一次 → 计数 +1 | 0.498 ms | 0.717 ms | **0.69×** |
| `Invoke`（间隔 100 ms） | 0.592 ms | 0.701 ms | **0.84×** |
| `Toggle` 一次 → 状态翻转 | 0.327 ms | 0.505 ms | **0.65×** |
| `SetValue` 一次 → 读回一致 | 0.589 ms | 0.912 ms | **0.65×** |
| `Toggle` 后立刻读状态 | 0.671 ms | 0.985 ms | **0.68×** |
| 鼠标真实点击 → 计数 +1 | 0.522 ms | 681 ms | **0.001×** |

同一批场景在**人工加压档（忙率 100%）**下再跑一遍：`Invoke` 0.502 ms、`Invoke→+1` 0.501 ms、`Toggle→翻转` 0.364 ms、`SetValue→读回` 0.621 ms、`Toggle 后读` 0.689 ms、点击 0.676 ms——和背景档同一量级，**动作层亚毫秒不是空载假象**。老包同档只按开箱口径跑（每个动作 501 ms、点击 681 ms），因为它的 `waitTime=0` 与 0.5 s 之间差的就是那句 `sleep`，与负载无关。

**鼠标点击的大差要拆成三份，不能一句 `simulateMove` 带过**（0.2.12 起按第三方独立复核的 2×2 矩阵重写）：

| 分量 | 老包代价 | 本层 |
|---|---|---|
| 尾部硬睡 `waitTime=0.5` | 500 ms | 无 |
| `Click()` 里写死的按住时长 `sleep(0.05)`（`waitTime=0` 也去不掉） | 50 ms | 默认 0，需要时传 `hold=0.05` |
| `simulateMove=True` 的光标平滑移动 | 110 ms（起点近）~ 411 ms（783 px 远） | 默认直连；`human_like` 打开后 0.10 s 走完 |

所以「同语义」（`simulateMove=False, waitTime=0`）下老包仍要 **~52 ms**、本层 ~1 ms（**40×~52×**）；开箱口径（`simulateMove=True` + 默认 waitTime）远处点击是 **1030 ms vs 本层 ~1.1 ms**。上表那 2.69 ms vs 115 ms 是「默认档 vs 默认档」，别拿它当唯一结论。

**这张表的数字依赖机器与起点，只当量级看**。口径：本机（双屏 3840×1080、主屏 1920×1080）、空载、
20 次取中位；「起点」是点击前光标到目标中心的像素距离。同一个 `simulateMove` 分量，两方各测一组，
差的是起点不是实现：

| 分量 | 起点很近 | 783 px | 另一组远景 |
|---|---|---|---|
| `simulateMove` 平滑移动 | 43.9 ms | 473 ms（起点 783 px） | 302 ms（起点 `(60,60)`） |
| 尾部硬睡 | 500 ms | 508.9 ms | — |
| 按住 `sleep(0.05)` | 50 ms | 53.9 ms | — |

所以引用这些数时请带上起点，或者干脆只记「老包固定搭进去 ~550 ms 的睡，本层是 1 ms 级」。

那「动作之后该等多久」怎么解决？老包的答案是猜一个固定时长，本层的答案是**等一个便宜的事实**（`spycore.uiapp.wait`）：

```python
from spycore.uiapp import actions, wait

base = label.name                      # 动作前取基线
actions.apply(button, actions.INVOKE)
wait.wait_change(lambda: label.name, base)        # 返回实际等了多久，实测 ~0.5 ms

actions.set_value(edit, 'abc')
wait.wait_value(edit, 'abc')                      # 写值的配套，别 sleep
```

`wait_change` / `wait_value` 默认 `interval=0`（紧凑轮询，读一次缓存属性约 0.15 ms，不会打满 CPU）。
`interval>0` 走 `time.sleep`，**实际步长比设定值粗**：Windows 定时精度约 1.5~2 ms，设 `1 ms` 实测约
`1.9 ms`、设 `200 ms×` 累计会偏长（第三方复核：k=200 实测 279 ms / 理论 150 ms，k=260 实测 894 ms / 理论 750 ms）。
要精确节拍就自己在外层控制，别指望 `interval` 是硬时钟；超时抛 `UiaTimeout` 并在消息里带上耗时与轮询次数，不返回 `False` 让调用方去猜。所以「点一下并确认生效」是 2.5 ms 级，而不是 500 ms 级，慢界面照样等得到（`timeout` 默认 5 s，可调）。

复跑：

```powershell
powershell.exe -ExecutionPolicy Bypass -File bench\action_target.ps1     # 先起靶窗
$env:PYTHONPATH='D:\ControlCatcher'; $env:PYTHONUTF8='1'
.\.venv\Scripts\python.exe bench\action_latency.py --stack new --rounds 3 --out new.json
D:\DoubaoOut\venv-orig\Scripts\python.exe bench\action_latency.py --stack old --old-nowait --rounds 3 --out old_nw.json
D:\DoubaoOut\venv-orig\Scripts\python.exe bench\action_latency.py --stack old --rounds 3 --out old.json
```

### 多屏：`ABSOLUTE` 必须配 `VIRTUALDESK`

`0.2.12` 修掉一个历史缺陷：`move_to` 只发 `MOUSEEVENTF_ABSOLUTE`，没带 `MOUSEEVENTF_VIRTUALDESK`，
于是 Windows 把 0~65535 按**主屏**宽度折算——双屏 3840×1080 下要 `x=883` 实际落到 `441`，副屏完全点不到。
现在坐标按虚拟屏归一化、标志位也带 `VIRTUALDESK`，实测主屏 `(100,100)/(883,127)/(1910,1070)` 与
副屏 `(2000,300)/(3700,900)` 落点误差**每轴** ≤1 px（欧氏最大 1.414 px，归一化取整造成），副屏窗口上 `click_center` 与
`actions.click` 均 3/3 命中。

### 多屏混合缩放：快路会自动让位，坐标口径不变

两块屏缩放不一样（一块 100%、一块 125%）是最容易被忽略的场景，这里的规则是**判断基准是「所有显示器」而不是「主屏」**：

- `monitor_dpis()` 直接返回每块屏的有效 DPI，例如 `[96, 120]`。诊断「我这台机器现在走不走快路」只看这一条。
- 全 96 才走快路；**只要有一块不是 96，快路立刻关闭**，坐标读写先钉线程上下文（per-monitor v2），再读。这样 125% 那块屏上的 `BoundingRectangle` 不会被系统按逻辑坐标虚拟化，覆盖率框和点击落在同一套物理像素里。
- 成本：钉上下文是**每线程一次**。`pin`/`restore` 会维护 `_TLS.aware`，稳态下混合缩放的开销和全 96 一样（一次时间比较），只有本线程第一次读写付那一对 P/Invoke。
- 改完缩放（或在程序里切了线程 DPI 上下文）调一次 `refresh_thread_dpi_state()`，缩放采样缓存立刻失效；不调的话最多脏 2 秒（TTL）。
- 判不出来（Win7 没 `shcore`、一块屏都问不到）保守返回「不是全 96」——宁慢不错。

门禁把这几条钉住了（`tests/test_dpi_fastpath.py`）：`[96,120]` 必须关快路并在 UNAWARE 线程上真的钉住、空 DPI 表必须保守关快路、`refresh` 必须同时清缩放缓存、已感知线程必须不重复 pin、`rect` 必须与裸读 `CurrentBoundingRectangle` 完全一致。

改系统缩放要注销才生效，所以「一台 100%、一台 125%」的硬件态很难在别人机器上现场造。`bench/mixed_scale_branch.py` 换个办法取真机证据：**在真双屏机上把混合缩放会走的那条路强制打开**（把「全 96」判据钉成 False），两块屏各放一个窗口，逐项比「快路 rect / 关快路 rect / 抓图像素」——三者必须一致。本机（双屏 3840×1080，副屏在右）实测 10 项全过：主屏窗 `(80,120,416,319)` 抓图 `336×199@(80,120)`，副屏窗 `(2000,120,2336,319)` 抓图 `336×199@(2000,120)`。它证明的是「切换前后坐标口径不变」，不证明 `GetDpiForMonitor` 真的返回 `[96,120]` 那一瞬——后者仍是注入单测的地盘。

### 拟人轨迹是可关的开关，不是默认行为

默认**不**拟人：一次 `SendInput` 移动 + 一次合批 `SendInput`（同一批里带 down/up），共 2 批 3 个事件（2.7 ms 级）。要人手轨迹（演示、拖拽、部分应用的「瞬移即非真人」试探）用开关：

```python
from spycore.uiapp import actions, input as I

I.set_human_like(True)                  # 全局开：16 步 / 总 0.10 s / 缓入缓出
I.set_human_like(True, steps=24, duration=0.3)   # 更慢更细
I.set_human_like(False)                 # 关掉（默认）
I.human_like_profile()                  # {'enabled': False, 'steps': 16, 'duration': 0.1}

with I.human_like():                    # 只在这一段用
    I.click_center(rect)

I.click_center(rect, human=True)        # 或者单次覆盖
actions.click(element, human=True, hold=0.05)    # 动作层也能带（仅坐标回退那条路有意义）
```

实测（副屏、起点距目标 647 px）：直连 24 ms / 拟人默认档 128 ms / 直连 `hold=0.05` 52 ms，
三种全部 3/3 命中。默认档共 **17 批 `SendInput` / 18 个事件**（16 步移动 + 1 批 down/up）——0.2.14 前是
18 批 / 19 个事件，末尾那一次重复移动是多余的（轨迹末步 `factor=1` 已经精确落点），第三方复核抓到后去掉了。代价是可控的：`steps` 与 `duration` 都由你定，不想要就一个 `False`。

### 连续调用和间断调用必须分开报（`0.8.0` 定下的口径）

动作层的比值**不能把连续调用和间断调用平均成一行**。独立验收里同一台机器上量出两种截然不同的结果：

- **连续调用**（同一目标紧接着做 40 次）：`Invoke` 0.774×、`SetValue` 0.834×、`Toggle` 0.603×，三项全领先（0.8.1 更正：0.8.0 这一行把 `Toggle` 与 `SetValue` 的数标反了，独立复核指出后按证据改正）；
- **间断调用**（每次之间空 100 ms，模拟人点一下歇一下）：`Toggle` 2.729×（p25~p75 宽到 0.365~3.029），单次摊薄后没有可比性——这 100 ms 里机器在干别的，比值主要反映对面负载漂移。

所以本项目的性能结论一律按「连续 / 间断」两列分别给，并且**附忙率中位数**；把两列混成一个均值会让「落后」或「领先」凭空出现。`0.4.0` 那张 10 项表是连续调用口径；闲时百分比（如「降到 30% 以下」）属于整机负载指标，不是本库的可优化项。

## 事件订阅（0.2.29 起）

老包只能轮询。`spycore.uiapp.events` 给一条专用 STA 线程 + 消息泵，把 UIA 的
事件回调转成队列，调用方按需取：

```python
from spycore.uiapp import events, quick

with quick.com_apartment():
    win = quick.window('spycore-action-target')
    bus = events.EventBus()                            # 一条事件线程，可挂多个订阅
    sub = bus.listen('focus', None, maxsize=32)        # 焦点必须整桌面级：target=None
    ...
    got = events.wait_for('focus', None, timeout=2)    # 只等一条
    sub.close()
    bus.close()
```

- `EventBus().listen(event, target=None, scope=None, callback=None, properties=None, maxsize=256)`
  回 `Subscription`：`get(timeout)` / `drain()` / `close()` / `received` / `dropped` / `errors`。
- 事件名用字符串（`'focus'`、`'invoke'`、`'property'`、`'structure'`、`'window_opened'`…共 30 个），
  也可以用 UIA 的整数 id；`events.EVENT_IDS` 是完整对照表。
- `target` 传 `Element` 就只听它（含子树），传 `None` 听整个桌面。
- 属性/结构事件优先把 `Element` 传给 `target`（按 element 级 + 精确属性订阅，实测最稳）；
  只给窗口 hwnd 时按该窗口子树订阅，窗口自身标题变化这类事件可能漏收——0.2.32 实测：
  同一窗口，传 element 收得到 `name` 变化，传 hwnd 收不到。
- `Element` 不能跨线程，所以 target 在注册时被压成纯数据（hwnd/automation_id/name/control_type），
  事件线程里再重新解析回元素。

**代价和天花板都测过，别按直觉用**：

| 项 | 实测 |
| --- | --- |
| `AddFocusChangedEventHandler` 注册 | **360~390 ms**（UIA 在建全局钩子） |
| 退订 | 6 ms |
| Invoke / 结构 / 属性 事件注册（窗口级） | 1.5~3.3 ms |
| 焦点事件投递延迟 | 12~14 ms |
| 连续 10 次聚焦 | **只收到 1 条**（UIA 合并事件） |
| 不泵消息 | 后续事件一条不来 |

另外注意「**首次注册**」这笔一次性代价。0.2.32 把 UIA 类型库随包带之后，实测长这样
（同机、机器非空载，两只独立进程各跑一遍）：

| 口径 | 实测（同一台机器，反复跑） |
|---|---|
| 首次 `listen` / `prewarm` | **0.3 s ~ 49 s**，多数落在 0.3~3.5 s |
| 同进程第二次 `listen` | 0.1~1.2 s |
| 先 `prewarm()` 再 `listen` | 方向不稳定：有时 4.7 s → 0.3 s，有时 0.8 s → 2.8 s |

结论按最保守的说法写：**这笔一次性开销主要由机器负载决定，`prewarm` 只能搬走其中一部分**，
剩下那部分跟着每次建总线/建 handler 走，预热省不掉。0.2.31 之前见过的 76 s 首次注册，
主因是 comtypes 现场生成类型库，那条路 0.2.32 已经堵上（包内带类型库），但「机器忙就慢」
这件事堵不掉 —— 所以 `listen` 的默认超时从 30 s 抬到 **120 s**（注册是配置类调用，等久点比报错好），再长请自己放大 `timeout=`。

`prewarm` 的用途就一个：启动时把这笔耗时**记到账上**，不让它混进「等事件」的里程碑。

```python
events.prewarm()          # 返回这次付出的毫秒数；重复调只回上次的值
```

三条硬结论：
1. **焦点事件是全局的**，`target` 必须传 `None`（UIA 只给桌面级入口），想「只听某个窗口的焦点」得自己按
   hwnd 过滤；注册慢就是慢，别放进热循环。
2. **事件会合并**，所以「收到几条」不能当「发生了几次」的判据，判据要落在状态上。
3. **WinForms/Win32 混合控件走 MSAA 桥只上报焦点事件**，Invoke 事件一条不来。要判断「按钮被点了」请
   用状态或像素，不要等事件。

基准：`python bench/events_probe.py`（数字落 `D:\DoubaoOut\events_probe.json`）。

## 按图找点（0.2.29 起）

老包既没有截图也没有模板匹配。`spycore.uiapp.capture` 现在自带一份**纯 Python、零依赖**
（不需要 Pillow / OpenCV / numpy）的容差模板匹配：

```python
from spycore.uiapp import capture

shot = capture.grab_window(hwnd)                      # 或 capture.grab(region)
tpl = capture.Template.from_shot(shot, rect)          # 从截图里抠一块当模板（屏幕坐标）
for hit in capture.find_image(tpl, shot=shot, tolerance=8, min_score=0.9):
    print(hit.left, hit.top, hit.score, hit.center)
tpl.save('icon.bmp')                                  # 模板可存盘，下次直接读
center = capture.find_anywhere_center(capture.Template.from_bmp('icon.bmp'),
                                      region=(0, 0, 1920, 1080))
```

- `Template.from_shot` / `from_bytes` / `from_bmp` / `to_shot`，`Shot.crop(rect)`。
- `find_image(template, region=, shot=, tolerance=12, min_score=0.85, max_results=1, step=1)`
  回 `Match(left, top, width, height, score, center)`；互相重叠的只留分最高的。
- `find_anywhere(...)` = 自己先截图再找，省一次 `grab` 的样板代码。

**耗时（实测，双屏 3840×1080、模板 160×32）**：

| 场景 | 耗时 |
| --- | --- |
| 窗口内 420×220，`step=1` | **16 ms**，score=1.0000，误差 ≤1px |
| 窗口内 `step=2` / `step=4` | 3.5 ms / 0.8 ms |
| 整屏 3840×1080，`step=1` | **1.05 s** |
| 整屏 `step=4` | 69 ms（**只对齐整数倍位置**，差 1 像素就整块对不上） |

所以：**优先给 `region`**，别默认整屏；`step>1` 只适合「先粗筛有没有」。找不到回空列表，
不会抛异常。

## 线程与 COM

UIA 的 COM 对象不能跨套间传。spycore 的约定：

- **并发采集前先 `quick.warmup()` 一次**（哪个线程都行）。没预热就 4 线程同时冷启动，实测 3/4 失败并抛裸 `COMError(-2147467259)`：首轮同时撞 comtypes 生成类型库 + 建 `CUIAutomation`。`0.2.1` 起 `Runtime.bind()` 内部有锁把首次绑定串行化，但**第一次**的初始化成本仍建议自己先付掉，别放进你的计时窗口。
- 每个线程自己 `thread_runtime()`（`quick.com_apartment()` 帮你建/销）；
- 跨线程只传**数据**（`LiveHit` / `TargetSeed` / dict），不传 `Element`；
- 复核、鼠标探测各走自己的常驻线程（`verify_worker()` / `live_worker()`），由 `ComWorker` 统一收口。

`Element` 现在带线程护栏（`0.2.3`）：创建时记住所属线程，越界使用时**第一次**给一条 `RuntimeWarning`（同一 runtime 只提醒一次），之后照旧可用——因为 COM 的隐式 marshaling 在多数 provider 上确实「碰巧能跑」，一刀切抛异常会把存量用法全打断。要把提醒变成硬错误，设环境变量 `SPYCORE_STRICT_THREAD=1`，越界直接抛 `UiaWrongThread`。护栏每次调用约 60 ns，不在热路上。

**套间契约（`0.8.0` 写清）**：护栏管的是**对象跨线程**，不是**套间类型**。`Runtime.bind()` 在 MTA 线程里直接调是允许的（`SPYCORE_MIXED` 与此无关），本层不会因为「你不在 STA」就拒你——UIA 客户端在 MTA 上本来就是合法用法。`SPYCORE_STRICT_THREAD=1` 下也只有一种情况抛 `UiaWrongThread`：**在 A 线程建的 `Element` 拿到 B 线程去用**。所以判断标准是一句话：**对象跟着线程走，套间随你**。要跨线程就把数据（`LiveHit` / `TargetSeed` / dict）带过去重新取元素，别把 `Element` 当快递。

## 错误模型

```python
from spycore.uiapp.errors import UiaError, UiaStale, UiaNotFound, UiaPatternUnsupported
```

`classify(exc, op=...)` 把 comtypes 的 COMError 转成上面这些；`UiaStale` 表示元素已失效（重试无意义），`UiaPatternUnsupported` 表示控件不支持该 Pattern（不是失败）。

**关窗/杀进程后的语义（0.2.2 起）**：provider 对已死元素回的是 `E_ACCESSDENIED (0x80070005)`，和真 UIPI 拦截同一个 HRESULT。本层会在出错路径上再做一次反向探测（拿同一元素读 ProcessId）：读得到 → 真权限问题，报 `UiaAccessDenied`；读不到 → 元素已不可达，报 **`UiaStale`**。所以「拿 `UiaStale` 分支去重定位」现在能正常收到信号。代价只在出错时多一次跨进程读，正常读取不受影响。

**窗口/子控件被销毁、进程还活着（`0.8.0` 起，`0.8.1` 补严）**：这条路上 provider **不报错**，而是乖乖回默认值 —— `name` 给 `''`、`rect` 给全零、`is_enabled` 给 **True**（这个「不空的默认值」是 0.8.0 漏判的根源）。现在**每次**读属性、读 `rect` 之前都先探一次 `IsWindow(NativeWindowHandle)`：句柄没了就抛 `UiaStale('元素已不可达（原生窗口/控件已销毁，进程仍在）')`。`same()` 在 `CompareElements` 之前先验双方活性，所以 `same(死, 死)` 也抛（不再回 True）。`wait_gone` 因此能正常返回 True。

判据是「**无条件先探**」而不是「以前读到过才探」：`0.8.0` 挂在「这条属性以前读到过值」上，于是「拿到元素先销毁、再读第一次」会静默回空值（独立验收第二轮 S3-1）。代价可控：读句柄那一次跨进程往返**每个元素只付一次**（缓存在 `_hwnd_cache`），之后每次判定只剩一次本机 `IsWindow`（约 0.1 µs）；非窗口元素句柄为 0，缓存后直接按「没证据」返回 False，不重复读，也不会因为「空名字窗口」误报（合法空名字照样读得出空串）。

门禁 `tests/test_stale_hwnd_destroy.py` 7 条，用真 `CreateWindowExW` 建 HWND 再 `DestroyWindow`。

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

## 兼容性与弃用（0.3.0 起，0.3.1 改为全包扫描）

**公开面是写下来的，不是猜的。** 包里每个模块都有显式 `__all__`；全包扫描下来
**29 个模块（其中 26 个公开）+ 3 个显式声明的内部模块，共 241 个公开名字**
（1.1.0 加 `quick.win32_rect` / `win32_class_name` / `win32_process_id` /
`rect_cross_check`、`props.IDENTITY_FIELD_KEYS`、`actions.VERIFY_MODES`；
0.7.0 加 `diag`；0.4.0 加 `screen.monitor_dpis` 并补记此前漏记的
`screen.refresh_thread_dpi_state`），
清单落在 `pkg/api_surface.txt`（人读版 `pkg/API.md`，两份都是自动生成、别手改）。
门禁除了比对快照，还盯着 README 里的数字：写错版本号或模块/名字个数就红
（`tests/test_readme_counts.py`）。

**模块范围靠发现，不靠清单。** 从 `spycore` 包根往下遍历所有非下划线模块——
新加一个模块不会被漏掉，只会被要求表态。0.3.0 用的是手写 13 个模块的白名单，
`locator` / `atomic` / `verdict` / `uiapi.*` / `runtime` / `patterns` 这些产品真在用的
模块因此一直在快照之外，门禁自带盲区；0.3.1 把这条路堵掉。

**表态只有三种**：

| 写法 | 含义 |
| --- | --- |
| `__all__ = ['a', 'b']` | 这几个名字是对外承诺 |
| `__all__ = ()` | 显式声明「内部模块，别用」：仍可 import，但不承诺任何名字 |
| 没有 `__all__` | 缺陷，门禁红 |

当前内部模块只有三个：`spycore.uiapp.metrics`（库内计时）、`spycore.uiapp.typelib`
（类型库落地与校验）、`spycore.uiapp.worker`（常驻 UIA 工作线程，对外入口是
`spycore.uiapi` 与 `spycore.uiapp.quick`）。

**表面以 `__all__` 为准，不看对象从哪来。** 模块级常量（dict / frozenset / int）
也是公开面的一部分——0.3.0 的取数把非函数对象漏掉了（属性表、控件类型名映射因此
没进快照），0.3.1 修掉：常量由类型与摘要自动描述（`dict 常量（12 项）`、
`int 常量 = 400`），不要求 docstring；可调用对象必须有 docstring 首行。

**两种导入写法都长期有效**：

```python
from spycore.uiapp.actions import apply      # 全路径：推荐，最明确
from spycore.uiapp import actions            # 包内子模块：也承诺，不靠 Python 的兜底行为
```

也就是说「包模块名」本身也算接口的一部分：`spycore.uiapp.actions` /
`spycore.uiapp.locator` / `spycore.uiapi.walk` 这类模块路径不会悄悄改名。

**同一批名字有两个入口时，两个都算数**：`spycore` 顶层的 15 个名字（`LiveHit` /
`TargetSeed` / `RecoverSpec` / `probe_point` / `resolve_seed` / `same_granularity` /
`live_worker` / `shutdown_live_worker` / `taskbar_seed` / `ComJob` / `ComWorker` /
`verify_worker` / `shutdown_verify_worker` / `COINIT_STA` / `__version__`）是
`spycore.live_access`、`spycore.com_runtime` 里同名对象的**再导出**，顶层是推荐入口，
原模块路径作为长期等价入口保留（不是过渡期，没有废弃时间表）。

门禁 `tests/test_api_surface.py` 每次都会拿现算结果和快照比对：

- 公开面变了而快照没更新 → **门禁红**，并打印差异；有意改面就
  `python _team/api_surface.py` 重新生成，让这次改动出现在提交 diff 里。
- 任何可调用公开名字缺 docstring 首行 → 红（「每个公开 API 有文档」这条是机械检查的）。
- 任何被扫到的模块没有显式 `__all__` → 红；内部模块清单变了 → 红（要显式改断言）。
- 扫到的模块数 / 公开名字数低于下界 → 红（防取数逻辑坏成「扫了个空」）。

版本号语义（1.0 起承诺，0.x 阶段先照着做）：

| 改动 | 版本位 |
| --- | --- |
| 修 bug、改内部实现、加可选参数（默认不变） | PATCH |
| 加公开名字、加模块 | MINOR |
| 删/改公开名字、改默认值、改语义 | MAJOR（1.x 内不做） |

弃用流程（少一步都不算数）：

1. 在名字的 docstring 里写「**0.x.y 起弃用，替代品是 …**」，并在调用时
   `warnings.warn(..., DeprecationWarning)`；
2. 至少保留**两个**小版本（跨大版本不自动清零，仍按两个小版本算）；
3. 到期再删，同时更新 `pkg/api_surface.txt` 并在「版本」一节写明删了什么、替代品是谁。

什么算破坏性变更（会跳 MAJOR）：删公开名字、改签名必选参数、改默认值、改返回值形状、
改异常类型、改坐标/单位口径、把「不抛」改成「抛」（或反过来）、把某个模块从公开改成内部
（`__all__ = ()`）、把再导出删掉。

## 许可

Apache License 2.0，见仓库根目录 `LICENSE`。Copyright 2026 MeSeanLi。

可以商用、改、闭源再分发；再分发时保留许可与版权声明、标注改过的文件。许可**明示授予专利许可**（第 3 条），也**不授予商标权**（第 6 条）——别用 `spycore` 当你自己产品的名字。

<a id="changelog"></a>

## 版本

### 1.1.0（2026-12-28）

主题：**给「点了之后那一下」补上可选的校验，给攒批读属性补上可裁的字段集，给 Win32 快路补上对账**。公开面**只加不改不删**（29 模块 / 235 → **241** 名字），1.0.0 写的每一行行为逐字保留——新能力全部走**默认值不变**的可选参数。

三件事的出处都不是拍脑袋：它们来自另一个产品（GCS）在这套库上实测暴露的真空——“单击零等待”那一档**根本不判控件死活**，`Invoke` 拿到 pattern 就发，窗口没了照样发；批量调用时每个节点 16 项属性各来一次跨进程往返，是那一侧唯一能线性压掉的开销。

**① 三档动作校验 `verify=`**（`actions.click / double_click / right_click / apply`）

| 档位 | 校验什么 | 代价（缓存树元素常态） | 适合 |
| --- | --- | --- | --- |
| `'none'`（默认） | 什么都不验，拿到 pattern 就发 | 基线 0.697 ms | 批量脚本、确信界面没动 |
| `'alive'` | 动作**前**判窗口句柄还在（`IsWindow`） | **+0.013 ms** | 想挡住“窗口已经没了” |
| `'identity'` | 动作前取身份指纹（缓存树里白拿 RuntimeId）、动作**后**再读一次比对 | **+0.079 ms**（+11%） | 人手动一两下、必须知道“点到的是不是同一个” |

`identity` 补的正是「动作后不校验」那个真空：`alive` 只判窗口在不在，**控件被重建会放行**；`identity` 在这种情况下抛 `UiaStale`（错误信息里带「重建」），调用侧据此分支到重新定位。实时元素（`cached=False`）上 `identity` 要现读两次，代价升到 +0.669 ms（+92%），这是它的最坏情形，已在 README 里写明而不是藏起来。

实测脚本 `bench/verify_tiers.py`：每档 300 次、**每轮随机打乱档位顺序**、同轮配对取差值。第一版按固定顺序轮转曾量出 `alive +0.232 ms` 的假象，改随机后消失——顺序偏差不是档位成本，这条写进脚本注释。基准里 `'none'` 三档都走 `Invoke`，所以差值不含鼠标移动。

`identity` 拿不到 RuntimeId（少数 provider 回空序列）时**记 `diag` 的 `action.verify_no_id` 并降级为存活校验**，不假装验过；非法档位值抛 `ActionUnsupported`，不静默当成 `'none'`。

**② 建树/查找按字段裁缓存 `fields=`**（`prime_subtree` / `find_all` / `descendants` / `runtime.cache_request_for`）

`props.IDENTITY_FIELD_KEYS` 是身份五项（`runtime_id, name, class_name, control_type, rect`）。`fields=None`（默认）取的就是 1.0.0 那两份固定请求**本身**，行为逐字一致；给了字段集才按它构造，并且同字段集共用一个请求实例。

```python
from spycore.uiapp.props import IDENTITY_FIELD_KEYS
rows = win.find_all(cached=True, fields=IDENTITY_FIELD_KEYS)   # 只带回身份五项
```

省的是 provider 每节点每项的往返——命中面越大越值。未知属性名抛 `ValueError` 并点出名字，空集抛 `ValueError`，裸字符串抛 `TypeError`（`fields='name'` 是写错了，不是“一个字段”）。注意：非缓存查找不问缓存请求，`fields` 只对 `cached=True` 有意义。

**③ Win32 捷径与对账**（`quick.win32_rect / win32_class_name / win32_process_id / rect_cross_check`）

`rect_cross_check(element)` 拿 UIA 的矩形与 `GetWindowRect` 比：UIA 仍是权威，不一致时**记 `diag` 的 `win32.rect_mismatch` 并照旧返回 UIA 的值**；句柄读不到记 `win32.hwnd_unreadable`。这是给“两种来源打架”留证据，不是替换取值来源。

**④ 事件增量样例**（`bench/event_recipes.py`，可直接抄）

三种变化各一段：`child_added` / `child_removed` / `property_changed`，全部**带兜底重枚举**。为什么必须带兜底，这一版的实测给了硬答案——WinForms 靶窗走 MSAA 桥，**三种变化一条事件都不来**（0/0/0），只能靠兜底：重枚举那一个支 **9.07~12.86 ms**。所以样例的写法是「事件来了就走增量，没来就重枚举」，而不是假设事件一定会来。

- 门禁（本版）：源码树 **1620 passed / 30 skipped / 414 subtests**（pyflakes OK、死属性 0 处）；新增 `tests/test_v110_verify_fields.py` 20 条 + `tests/test_v110_verify_live.py` 5 条真机用例。
- 发现并修掉的自身缺陷：`find_all(cached=False)` 一度会白取一次缓存请求，让 10 条既有 `depth` 用例（替身不实现缓存请求）直接红；改成只在 `cached=True` 时才取，非缓存路径回到 1.0.0 的行为。

### 1.0.0（2026-12-28）

主题：**到 1.0 了**。公开面（29 模块 / 235 名字）自此冻结：1.x 内只加、不改名、不删；要动就等 2.0。这一版没有新功能，只有第三轮独立复验报的两条建议的对账，以及把「1.0 意味着什么」写清楚。

**为什么敢说 1.0**：功能不再靠「我这边测过」自证，而是三轮**另一个 AI 在自己干净 venv 里、自己写靶窗、自己写用例**的独立验收接力——

| 轮次 | 版本 | 结论 | 报回来的问题 | 处置 |
|---|---|---|---|---|
| 第一轮 | 0.7.0 | 不够 1.0 | 1 严重 + 3 一般 + 2 建议 | 0.8.0 逐条闭环 |
| 第二轮 | 0.8.0 | 不够 1.0 | 2 一般（`same(死,死)`、销毁后 `is_enabled`）+ 1 口径 + 2 建议 | 0.8.1 逐条闭环 |
| 第三轮 | 0.8.1 | **够 1.0.0** | 严重 0 / 一般 0 / 建议 2 | 本版闭环 |

第三轮那两条建议都是「文档与构建口径」，不是功能缺陷：① README 只写了源码树门禁数、没写发布树数与环境前提；② sdist 里的 `pkg/api_surface.txt` 版本行是 `'0.0.0+source'`，在装过包的 venv 里跑同一份源码会被 `importlib.metadata` 读成 `'0.8.1'`，让公开面门禁误红。前者写进 0.8.1 章，后者改成「比对时两边都剔掉 `__version__` 取值行、各仍须恰好一行」（名字集合与说明照旧逐字节比）。

**第三轮实测（对方数字，不是我方自测）**：`same` 三态与三条销毁路径全 PASS；未预读即销毁也抛；非窗口元素 1,000 次读零误报、空名窗口 200 次读零误报；杀进程老路仍 `UiaStale`；连续列 14 项无 ≥1.2×，`name` 1.006×、`is_enabled` 1.005×、`rect` 1.009×；`find_first` 同范围 1.009×、默认 1.007×。

**1.0 的门槛就四条**，都在这份 README 里可复跑：① 公开面冻结且有机器快照门禁；② 同口径 A/B 不弱于 `uiautomation 2.0.29`（连续 / 间断分列报）；③ 每条降级路径自己留痕、不把「读不到」说成「没有」；④ 独立验收问题清零。

- 门禁（本版）：源码树 **1595 passed / 30 skipped / 410 subtests**（pyflakes OK、死属性 0 处）；发布树 **546 passed / 80 subtests**（先起两个靶窗）。
- 分发：GitHub Release 的轮子 + sdist；PyPI 仍缺 token，CI 因 PAT 缺 `workflow` 作用域推不上去，这两条不藏在「已知问题」里当没看见。

### 0.8.1（2026-12-28）

主题：**第二轮独立复验的两条一般级缺陷清零，一条计量口径补齐**。公开面一个名字都没动（仍 29 模块 / 235 名字），改动集中在 `element.py` 的失效判据上。

- **`S2-1`：`same(死, 死)` 不再回 True**。`CompareElements` 对「两边是同一个已销毁指针」会老实回 True，走不到「判等失败再探句柄」那条分支，于是「两个都死了」被判成「相等」。现在 `same()` 在调 `CompareElements` **之前**先验双方活性，任一已死即抛 `UiaStale`。
- **`S2-2`：销毁后 `is_enabled` 不再静默 True**。0.8.0 的判据是「这条属性以前读到过非空值」，而 `is_enabled=True` 恰恰是**不空的默认值**，触发不了它。现在读前无条件探句柄，不看读到的值空不空。
- **`S3-1`：先销毁再读第一次也不再静默**。0.8.0 挂在「以前读到过」上，这条路会漏。现在判据与是否读过无关（代价见「销毁语义」段：读句柄每元素一次、之后每次 `IsWindow`）。新增 `test_first_read_after_destroy_without_prior_read_raises`，`tests/test_stale_hwnd_destroy.py` 由 4 条到 7 条。
- **`S2-3`：`find_first_name` 1.408× 是搜索范围不对等，不是退化**。老包 `Exists(0)` 只搜一层（`searchDepth=1`），`find_first` 默认 `depth=None` 搜整棵子树；同范围复测 1.068×（0.7.0 与 0.8.0 各量一次结论一致）。已在「测量陷阱」节写清，并给出「要贴身比就用 `depth=1`」的做法。
- **`S3-2`：更正 0.8.0 章里 `Toggle` / `SetValue` 标反的比值**（正确为 `Invoke` 0.774×、`SetValue` 0.834×、`Toggle` 0.603×）。
- **顺手修掉两条测试自身的环境依赖**：`test_events_live` 里两条「短超时」用例原来假定这 50 ms 内没人动焦点，本机常年有别的自动化在跑，会假红；改成用 `predicate=lambda _e: False` 把噪音全过滤，超时变成确定事件。`test_invalid_arg_retry` 的替身原来对**任何** `Current*` 都回 50000，导致 `NativeWindowHandle` 也回一个不存在的句柄、被判「已销毁」；替身改成只拦被测的那一条属性（真实 provider 对非窗口元素回 0）。
- 门禁：源码树 **1595 passed / 30 skipped / 410 subtests**（0.8.0 的 1592 + 3 条失效判据；另外两条测试自身修正不新增用例数）；发布树（本仓库，先起两个靶窗再跑）**546 passed / 80 subtests**。
- **跑门禁的环境前提**（独立验收在 sdist 树里跑时按这条对账）：① 发布树那 546 条里有 4 条属「事件 / 窗口等待」类，必须先起 `bench/action_target.ps1` 与 `bench/bulk_target.ps1` 两个靶窗，否则会红成环境问题；② `tests/test_events_live.py`、`tests/test_diag.py` 用到 `tkinter`，精简版 Python（无 tkinter）会 skip 或 error；③ `tests/test_uiapp_core.py` 老用例里用 `ctypes.COMError`，Python 3.13 已移除该类，属测试自身年代问题（产品侧用 `comtypes.COMError`）。sdist 分发包**不带** `tests/` 全集，所以「546」只能在发布树（仓库内）复跑，不能拿 sdist 解出来的目录对账。

### 0.8.0（2026-12-28）

主题：**把独立验收报的 5 条问题闭环**。一条真缺陷（销毁后静默失效）修到源头并补 4 条真 HWND 回归；两条计量/契约口径写进文档成为可复跑规则；一条性能项实测后判定「不值得改」并把原因写下来；一条文档自相矛盾加机器门禁。公开面一个名字都没动（仍 29 模块 / 235 名字）。

- **修 `S1-1`：窗口/子控件销毁后静默失效**（严重级，唯一一条）。以前 provider 对已死元素不报错，只回空值：`name` 变 `''`、`rect` 变全零、`is_enabled` 变 True、`same()` 回 False 不抛、`wait_gone` 超时——和 README「不把读不到当成没有」正相反。现在 `element.py` 给每条属性记「以前读到过非空值」，之后再读到空值时探一次 `IsWindow(NativeWindowHandle)`，句柄没了抛 `UiaStale`；当前 `same()`、`wait._alive` 同样接这条判据。从没读到过非空值的新元素不探、不误报（这条在 0.8.1 已改成无条件先探，见上）。门禁 `tests/test_stale_hwnd_destroy.py` 4 条，真 `CreateWindowExW` + `DestroyWindow`。
- **`S2-1` 查清后不改**：独立验收量到 `find_first(name=...)` 稳定 1.12×。拆解基准 `bench/find_first_probe.py` 显示差别在 provider 侧：`raw_children()` 一次枚举整层 1.54 ms、单次 `name` 只有 0.019 ms、walker 三跳 0.83 ms，而老包与 provider 的 `FindFirst` 单次就在 0.77~1.48 ms 之间随忙率漂。试过在 `locator.find_first` 前插 raw walker 早停：全量测下来没有更快，反而在深度 1 上多一次整层枚举、并让两条既有契约（深度 1 只发一次 `FindFirst(Children)`、控件视图命中不许多走 raw）变红。**结论：撤销该改动，这一层保持一次条件搜索**，理由与实测数字写在此处和代码注释里，不留给下一个人重走一遍。
- **`S2-2` 计量口径**：新增「连续调用和间断调用必须分开报」一节，附独立验收的两种比值，要求性能结论按两列分别给并附忙率——混成均值会凭空造出领先或落后。
- **`S3-1` 文档自相矛盾**：现状段写 29 模块 / 235 名字，「兼容性与弃用」节还留着 0.4.0 的 28 / 229。已改文，并新增 `tests/test_readme_counts.py` 3 条：从 `api_surface.txt` 数出公开名字总数与现状段对齐、现状段不许再出现 `28 个模块` / `229`（历史章节里的旧数字是当时事实，不动）。
- **`S3-2` 套间契约**：新增「套间契约」一段——护栏管对象跨线程，不管套间；MTA 里 `Runtime.bind()` 合法，`SPYCORE_STRICT_THREAD=1` 只对「A 线程的 `Element` 拿到 B 线程用」抛 `UiaWrongThread`。
- 门禁：源码树 **1592 passed / 30 skipped / 410 subtests**（0.7.0 的 1585 + 新增 7 条）。

### 0.7.0（2026-12-28）

主题：**失败归因统一——每条降级路径都自己留痕**。这一版动的是可观测性，正常路径一行没改；公开面**加**了一个模块（29 模块 / 235 名字），没有改名、没有删名。

- **新增 `spycore.uiapp.diag`**：`record(reason)` 记一笔降级，`counters()` 拿快照，`reset()` 清零，`total()` 看总数，`describe(key)` 把键翻成人话，`REASONS` 是全集。**永不抛**（计数不许反过来打断自动化），线程安全（单锁，键很少），只有降级才记（正常路径不进，免得计数器变性能日志还拖慢快路）。
- **九条降级路埋点**：模式动作被拒（`action.pattern_refused`）、退坐标点击（`action.point_fallback`）、comtypes 快路建 IUIAutomation 失败（`runtime.create_fallback`）、类型库缓存未命中与缓存不可写（`typelib.cache_miss` / `typelib.cache_unwritable`）、句柄反查失败（`quick.hwnd_fastpath_fail`）、探候选不适用退逐层（`locator.probe_fallback`）、多屏 DPI 不一致与判不出来（`screen.fastpath_off_mixed` / `screen.fastpath_off_unknown`）。最后两条只在**掉下快路那一刻**记一笔，不在 2 秒 TTL 的热路上反复涨数。
- **门禁双向对齐**（`tests/test_diag.py`，10 条）：扫源码所有 `diag.record('键')` 的 AST 调用，断言「埋了的键都登记了」「登记的键都有人埋」——防「加了埋点忘了登记」和「登记了没埋」两种假承诺；另有真路径测试（Tk 靶窗上点一次按钮，退坐标就必须涨 1，走模式路径就不许涨）。
- 门禁：源码树 **1585 passed / 30 skipped / 409 subtests**；发布树同步新增 `test_diag.py` 与 `examples/10_diag.py`。

### 0.6.0（2026-12-28）

主题：**文档与分发**——把「示例能直接跑」「源码包能自证」「元数据经得起检查」三件事做成门禁，公开面一个名字都没动。

- **`examples/` 九个自包含示例**：从最小自检（`01_hello_uia.py`）到动作、等待、事件、按图找点、屏幕点反查（`09_point_probe.py`）。缺环境的打印 `SKIP` 退 0，不算失败。门禁 `tests/test_examples_run.py` 每次都真跑一遍——示例腐烂得比代码快，不跑就会变成谎话；同时断言 README 逐个列出文件名，防止「有示例但没人知道」。
- **API 文档覆盖门禁** `tests/test_api_docs_coverage.py`：解析 `api_surface.txt` 与 `API.md`，断言模块集合一致、名字集合一致、每个 callable 摘要有实质内容、`API.md` 声明自己是自动生成的。以前「文档覆盖」是靠人记得住，现在是被机器抓住。
- **写示例时修掉三处 API 口径错**（原来是示例写错，不是库错）：`Element.children` 是**方法**要 `children()`；`build_tree` 返回 `tuple[Node, bool]`，第二项是 truncated；`screen.contains_point(x, y, bounds=None)` 是三个参数。另澄清一处语义：`wait.wait_until` 返回 **predicate 的返回值本身**，不是耗时；`wait_change` / `wait_value` 才返回秒数。
- **sdist 能自证**：新增 `MANIFEST.in`，源码包带 README / LICENSE / `pkg/API.md` / `api_surface.txt` / `examples/` / `bench/` / `tests/`。验收方式是「用 sdist 回建轮子再逐文件对账」：**38 个文件、272,633 字节、每个文件 SHA256 全等**——源码包不缺东西，否则回建就会少文件或改内容。
- `twine check` 对轮子与 sdist **双双 PASSED**；干净 venv 从 **sdist** 装出来跑冒烟 **29 项全过**（新增元数据 Summary/License、依赖形状、轮子里没有 `examples`、顶层再导出下界、按示例路径跑通 5 项）。
- 门禁：源码树 **1575 passed / 30 skipped / 397 subtests**；发布树 **525 passed / 1 skipped / 68 subtests**（示例与文档两条测试也进了发布仓库，跟着一起跑）。

### 0.5.0（2026-12-28）

主题：**启动延迟**（0.4.0 之后唯一还落后的一段）。三条改动全部围绕「别为新进程付白钱」，公开面一个名字都没动。

- **类型库编译缓存**：`typelib` 新增 `_declared_version` / `_cache_root` / `_cache_path` / `_cache_load` / `_cache_store`，`_load_compat` 改成「先查缓存、未命中才编译并落盘」。键 = 源码 mtime_ns + size + 生成物声明版本 + comtypes major.minor + py 版本 + 模块名；三者任一不符就不命中。缓存写在 `%LOCALAPPDATA%\spycore_typelib\py3xx\`，写不进去退系统临时目录，**永不抛**。
- **顶层懒取**：`spycore/__init__.py` 的 14 个再导出名字改走 `__getattr__` + 静态 `_LAZY` 表；`import spycore` 从 220 ms 降到 12 ms。`__all__` / `dir` / `AttributeError` 语义照旧（不存在的名字仍然抛 AttributeError）。
- **绑定快路**：`runtime._create_uia` 先试 `comtypes.CoCreateInstance(CUIAutomation._reg_clsid_, clsctx=CLSCTX_ALL)`，异常退回 `comtypes.client.CreateObject`。正常 vendored/cached 路径下 `comtypes.client` 完全不导入。
- 数据：栈内 200.8 ms vs 219.4 ms（**0.92×**），import 95.7 vs 113.5（0.84×），找窗 4.4 vs 57.9 ms（0.08×）；整进程墙钟 329 vs 344 ms（0.96×）。
- 门禁：源码树 **1567 passed / 31 skipped / 349 subtests**（新增 `tests/test_typelib_cache.py` 6 条、`tests/test_lazy_entry.py` 5 条）；公开面仍是 28 模块 / 229 名字。

### 0.4.0（2026-12-28）

**主题：性能兑现——把「不弱于老包」从口头结论变成两档可复跑的 10 项全表。**

- 性能门槛换成「两档负载 + 只看比值」：背景档（忙率中位 58%）与人工加压档（100%）各 15 轮 × 40 次、同进程逐次交替、每轮翻转顺序。结果两档一致：**领先 2 项、持平 8 项、落后 0 项**（明细见「性能」章第一张表）。这台机器做不到空载（多 AI 常驻，忙率中位 55.5%），所以绝对值不当基线，这一点如实写进 README 而不是藏起来。
- 修掉唯一真落后过的一项 `rect`（1.10× → 1.01×）：`ctypes` argtypes 从每次调用改到 import 时配一次；线程是否已 per-monitor v2 按线程缓存；再加**全屏 96 DPI 快路**——全 96 时系统不虚拟化坐标，钉上下文纯属白花钱，每次读的两次 P/Invoke 降为一次浮点比较（快路开销 0.17~0.20 µs / 次，首次扫描 134 µs）。
- **多屏混合缩放**（一块 100%、一块 125%）：快路以「所有显示器都是 96」为前提，混合时自动关闭，坐标一律先钉 per-monitor v2 再读，正确性不受影响；钉一次之后由每线程缓存接住，稳态开销与全 96 相同。新增公开 `screen.monitor_dpis()` 报每块屏 DPI，`refresh_thread_dpi_state()` 同时清缩放缓存，TTL 由 5 s 收到 2 s。门禁用 `[96,120]` 注入把这套判据钉住（`tests/test_dpi_fastpath.py` 7 → 11 条）。
- **动作层同口径复测**：老包关掉 `waitTime` 后，`Invoke`/`Toggle`/`SetValue` 六项 0.65×~0.84×，鼠标点击 0.522 ms vs 681 ms；同一批场景在忙率 100% 下复跑仍亚毫秒。
- 公开面：28 个模块 / **229** 个公开名字（加 `screen.monitor_dpis`，并补记 0.4.0 早前漏记的 `screen.refresh_thread_dpi_state`）。

### 0.3.1（2026-12-27）

这一版修的是 0.3.0 自己留下的**两个盲区**——由包的第一个真实消费者（豆包主线的
GCS / GlobalControlSpy）在跟版评审里点出来的，清单和证据都在
`_team/ASK_NEIGHBOR_20261227.md`。

**问题一：冻结的是白名单，不是整个包。** 0.3.0 说「13 个公开模块 / 149 个名字」，
但那 13 个是手写列出来的。产品 100% 依赖的 `spycore.uiapp.locator`（定位解释器、
`walk` / `diagnose` / 8 个诊断常量）、`spycore.atomic`、`spycore.verdict`、
`spycore.uiapi.*`、`spycore.uiapp.runtime` / `patterns` 全都不在表里，
等于**公开面没盖住真正在用的东西**。

**问题二：模块级常量被取数逻辑整类漏掉。** 0.3.0 用 `obj.__module__ == 模块名`
过滤「本模块自己定义的」，副作用是所有 dict / frozenset / int 常量（属性表
`PROPERTY_IDS`、控件类型名映射 `CONTROL_TYPE_LEGACY_IDS` 等）都消失了。

**改法**

1. `discover_modules()` **全包扫描**：从包根往下的非下划线模块全部纳入，
   白名单删除。新模块不会被漏掉，只会被要求表态。
2. 表面以 `__all__` 为准，不再看对象哪来的；常量由类型与摘要自动描述。
3. 13 个原本没 `__all__` 的模块全部补上：`locator`(16)、`live_access`(21)、
   `verdict`(5)、`com_runtime`(4)、`patterns`(4)、`runtime`(3)、`uiapi.walk`(3)、
   `uiapi.session`(2)、`uiapi.cache_walk`(1)、`uiapi.guard`(1)；
   `metrics` / `typelib` / `worker` 显式 `__all__ = ()` 声明为内部模块。
4. `props.__all__` 补 5 个常量（`PROPERTY_IDS`、`PROPERTY_NAME_PIDS`、
   `CONTROL_TYPE_LEGACY_IDS`、`CONTROL_TYPE_LEGACY_NAMES`、`ELEMENT_VALUED_PIDS`），
   `patterns` 补 `PATTERN_IDS`。
5. 门禁从 3 条变 4 条：加了「内部模块清单固定」「模块数/名字数有下界」两条，
   防的正是「扫了个空还报绿」。
6. README「兼容性与弃用」重写：三种表态、两种导入写法都承诺、顶层与模块路径两个
   入口等价且都长期有效、什么算破坏性变更（含「公开改成内部」）。

**结果**：13 个模块 / 149 个名字 → **28 个模块（25 公开 + 3 内部）/ 227 个名字**。

**顺手补的文档**：`verdict.area` 缺 docstring（它同时被 `atomic` 再导出，
一处缺两处红），已补。取数口径变更后唯一的「缺说明」就是这一条，其余 226 个
可调用名字本来就有文档。

### 0.3.0（2026-12-27）

这一版是 **1.0 的第一条门槛：把公开面钉住**。以前「什么算公开 API」是隐式的——
有的模块有 `__all__`、有的没有，等于外面能用什么靠 `dir()` 猜。

**做了什么**

1. 13 个公开模块全部补上**显式 `__all__`**，共 **149 个公开名字**（只算本模块自己定义的，
   不把 import 进来的名字算成对外表面）。`element`、`quick`、`wait`、`window` 之前一个
   `__all__` 都没有，现在是写下来的。
2. 生成两份文件：`pkg/api_surface.txt`（机器比对用）与 `pkg/API.md`（人读版），
   都由 `_team/api_surface.py` 从代码生成。
3. 新增门禁 `tests/test_api_surface.py`：现算 vs 快照逐字节比对；不一致就红并打印 diff。
   **自证过一次**：临时从 `capture.__all__` 删掉 `save_bmp`，门禁立刻红并指出
   `- save_bmp function 存成 BMP，返回写入字节数。`；还原后三条用例全过。
4. 补齐 4 个缺说明的公开函数（`input.send_vk`、`window.minimize` / `maximize` /
   `is_minimized`）与 2 个模块级导出函数的 docstring——「每个公开 API 有文档」现在是
   机械检查的，不是靠人盯。
5. README 新增「兼容性与弃用」一节：版本位语义、弃用三步流程、什么算破坏性变更。

**取数口径（0.3.1 起已作废，见上一节）**：当时用的是显式 13 个模块的清单——正是
0.3.1 要修的白名单盲区；同时靠 `obj.__module__` 判「本模块定义」，把模块级常量漏掉了。

### 0.2.34（2026-12-27）

这一版动的是**事件注册阻塞调用线程**这个真痛点。

0.2.33 在同一台机器上实测到：进程里第一次注册事件在机器忙时要 **240 秒**才能返回
（0.2.32 空载口径是 0.3~49 s）。同步的 `listen()` 会把调用线程一起冻住 4 分钟，
对一个「装到别人机器上」的库来说这不能接受。

新增 `EventBus.listen_nowait()`：**参数和 `listen()` 完全一样，但不等注册完成**，
立刻返回一个 `PendingSubscription`；注册照旧跑在事件线程上。

```python
bus = spycore.uiapp.events.EventBus()
pending = bus.listen_nowait('FocusChanged')   # 立刻返回，毫秒级
do_your_other_work()                          # 这期间注册在后台进行
sub = pending.wait(timeout=300)               # 真要用再等，拿到的是普通 Subscription
```

`PendingSubscription` 的接口：

| 成员 | 行为 |
| --- | --- |
| `done` | 注册有没有结论（成功或失败） |
| `subscription` | 注册完成后拿到订阅；没完成回 `None`，**不抛** |
| `wait(timeout=None)` | 等注册完成并返回 `Subscription`；超时抛带归因的 `UiaError` |
| `cancel()` | 放弃这次订阅。注册还在路上也能取消（注销排在同一队列后面，FIFO 保证顺序） |
| `with pending as sub:` | 等价于 `wait()`，退出时 `cancel()` |

两条设计约定：

- **参数错误在返回前就抛**（比如给全局的 `FocusChanged` 传了 target），不会把错藏到
  `wait()` 里——异步化只该异步「等待」，不该异步「校验」。
- 注册失败原样抛，消息里带「注册 N 秒未返回」的归因和当时的建议，不静默吞。

老代码不受影响：`listen()` 行为没变，仍是同步等待；不想被冻住就换 `listen_nowait()`。

**门禁**：1545 passed / 30 skipped / 331 subtests（新增 4 条真机用例：立刻返回的耗时上界、
同步与异步订阅并存互不干扰、注册未完成即取消、参数错立刻抛），`pyflakes` 干净，
死属性门禁命中 0 处。

### 0.2.33（2026-12-27）

这一版不加 API，补的是**证据**：非 100% 缩放下坐标口径到底对不对。以前的结论只有 100%
一档的实测，WorkBuddy 复核时也只跑了 100%，等于最大的一个未知项一直挂着。

主屏依次改到 **125% / 150%**，同一套脚本各跑一遍，再还原 100% 复跑：

| 检查项 | 100% | 125% | 150% |
| --- | --- | --- | --- |
| 能读到真实 DPI（不感知时会被虚拟化成 96） | 96 | **120** | **144** |
| 整屏抓图覆盖所有屏物理并集 | 3840×1080 | 3840×1080 | 3840×1080 |
| UIA `rect` == Win32 `GetWindowRect` | ✅ | ✅ | ✅ |
| 抓图尺寸 == 窗口物理尺寸 | 420×220 | 525×275 | 630×330 |
| 按钮中心按点取控件命中自己 | ✅ | ✅ | ✅ |
| 真实点击落到按钮上（计数变化） | ✅ | ✅ | ✅ |
| 副屏（另一块 96 DPI 屏）同口径 | ✅ | ✅（混合 DPI） | ✅（混合 DPI） |

关键事实：**不感知 DPI 的进程在 125% 下会把 1920×1080 的屏报成 1536×864、DPI 报成 96**
（150% 下报成 1280×720）。这种错位看起来一切正常，坐标却整体缩了一圈，只有拿 Win32
物理矩形与真实点击对账才抓得到。spycore 每次读之前把调用线程钉成 per-monitor v2，
所以任何缩放下读到的都是物理像素。

复跑：`python bench/dpi_matrix.py`（改完系统缩放再跑一遍即可复验）。
新增 `tests/test_rect_win32_live.py` 把这条口径变成真机用例（含"新线程里读"与
"抓图尺寸对账"），换缩放值跑全量就等于复验一次。

**这一版顺手抓到一个真产品缺陷**：`capture.grab_window()` 里的 `GetWindowRect` 和
`capture.virtual_screen()` 里的 `GetSystemMetrics` 之前**没钉 DPI**——100% 下看不出来，
125% 下它们返回逻辑值（420×220），而 `Element.rect` 给的是物理值（525×275），抓图尺寸
与元素矩形对不上，还连带把 `find_anywhere(region=...)` 压死。现在这两处（以及
`PrintWindow` 的绘制段）全部包进 `physical_coords()`：**截图坐标系与元素坐标系在
任何缩放下都是同一套物理像素**。

顺带修掉四处**测试假红 / 测试口径错误**（都是这轮换缩放下暴露的，不是产品缺陷）：

1. `test_template_live.py` 在**模块导入时**记下靶窗 HWND，窗口中途被关掉就变成
   `'NoneType' has no attribute 'find_first'`；改成每次用前重找，找不到就 skip。
2. `test_events_live.py` 靠"抢靶窗前台 + UIA SetFocus"造焦点，后台进程抢不到前台时
   `SetFocus` 是空操作，事件自然不来。现在主用例改用**本进程内两个 tk 窗口交替抢焦点**
   （自带焦点，不依赖前台锁），SetFocus 那条单独留着、抢不到前台就 skip；
   并且 tk 窗口必须在创建它的线程里 `destroy()`——否则 `_default_root` 被换掉，
   后面的 GCS 配置对话框用例会报 `image "pyimageNN" does not exist`（真踩到过）。
3. `_team/check_all.ps1` 加"靶窗自举"：跑全量前若两个靶窗不在就自己起，避免
   "环境没开"被算成跳过、把用例数压下去（之前一轮就是这么掉到 1511 passed / 58 skipped）。
4. 两条用例本身的口径写错了，属于"测试错、代码对"：
   - `test_dpi.py` 两处 `assertAlmostEqual(..., places=6)` 断言 tk 的 `scaling` 精确等于
     常量——tk 自己存这个值就有量化误差（回填 1.3333，读回 1.3346 见过），改成 `delta=0.002`，
     真漂移是 0.1 量级，照样抓得住；
   - `test_template_live.py::test_find_anywhere_in_region` 拿 `PrintWindow` 的截图做模板、
     到屏幕区域 `BitBlt` 的截图里去找。100% 下两条路像素完全一致所以能过；**非 100% 缩放时
     DPI 不感知的程序会被系统拉伸重采样**，PrintWindow 拿到的是它自己的原样内容、屏幕拿到
     的是拉伸后的模糊图，两条路本来就不该相等。改成同一路取样（模板与待搜图都来自
     `capture.grab(rect=...)`），这条用例才是在测 `find_anywhere` 的坐标换算，而不是测两条
     截图链路像素是否会撞车。

顺带一条做不通的路线留档：想用 `DisplayConfigSetDeviceInfo` +
`DISPLAYCONFIG_DEVICE_INFO_{GET,SET}_SOURCE_DPI_SCALE` 直接改缩放，本机 Windows 上
无论 header.id 填 source 还是 target、无论 GET 还是 SET，一律返回
`ERROR_INVALID_PARAMETER (87)`——这条内部接口在本机不可用，改缩放只能走「设置」界面
（`_team/_probe_set_scale.py` 用 spycore 自己点下拉框完成，顺带也是一次 XAML 靶测）。

### 0.2.32（2026-12-27）

WorkBuddy 独立测试 0.2.31 的报告（自己建干净 venv、只用轮子 + comtypes、自己写 35 条用例、
不引用我方 1519 条门禁）：**30 通过 / 5 失败**。这一版把它点名的三件事修掉，并改正两处我们
自己写错的口径。

**1. 关窗后的 `wait` 不再漏裸 `COMError`（G02b，真缺陷）**

provider 关窗后对 `ControlType` 回 `E_ACCESSDENIED (0x80070005)` 时，`wait_gone` 冒出来的是
`_ctypes.COMError(-2147024891)`，而同元素读 `name` 正确抛 `UiaStale` —— 同一种失效两种异常，
调用方没法统一处理。修法是把 `wait._alive` 接回 `Element._read_live`：失效判定、
`E_ACCESSDENIED` 反向探测、HRESULT 翻译都在那一条路上，`wait` 不再有自己的旁路。
`wait_exists` / `wait_gone` / `wait_until` / `run_with_deadline` 一起受益。

**2. `E_INVALIDARG` 有界重试（H02，部分解决）**

多线程冷启动时读桌面根偶发 `0x80070057`。这一版做了两件事，并且**如实说明只解决了一半**：

- `Element._read_live` 对 `E_INVALIDARG` 做 3 次有界重试 —— 真·竞态能救回来，
  「provider 不支持这项属性」重试三次照抛，不洗白；
- 重试用尽时把两种真原因写进消息：`pid=30003（属性不支持，或新建线程首读桌面 provider 的
  瞬时故障；换长驻线程重试）`，而不是留一个裸 HRESULT。

**没解决的部分**（五支探针的结论，都留在仓库外的复现脚本里）：失败只在「每轮新建 6 条 STA
线程、只读一次就退出」的口径下出现（60 轮 × 6 线程，多次跑出来 2~64 次失败），而 6 条**复用**
线程连读 180 次是 0 失败；同一线程里连换两个新根、甚至 `CoUninitialize` + `CoInitialize`
重开套间都救不回来（0/3 救回）。也就是说坏的是那条**新建线程的套间**，不是根指针，
不是我们能从库内修好的东西。所以这一版给的是：重试 + 可诊断消息 + 明确契约 ——
**每条 COM 线程要长驻，别每次调用新建一条**。

**3. UIA 类型库随包带（D 项，部署风险）**

以前靠 `comtypes.client.GetModule('UIAutomationCore.dll')` 在运行期现场生成三份 `.py` 到
`%TEMP%\comtypes_cache`：冷机实测 **64.8~90.5 s**，且目标机 `%TEMP%` 不可写就直接崩
（`runtime.py` 的注释早就写着「打包时必须 vendor」，一直没做）。这一版把生成物放进
`spycore/uiapp/_typelib/`，绑定顺序变成「`comtypes.gen` 里已有 → 用包内那份 → 最后才现场生成」，
包内那份注册进 `sys.modules`（不写 Temp）。守卫是 `tests/test_typelib_vendor.py`：三个文件
真在包里、能独立加载、把 `GetModule` 打成必抛也照样能取到桌面根。生成物不参与 lint（手改会被
下一次重生成覆盖），这一点在 `_team/check_all.ps1` 与 CI 里都写了原因。

**4. 两处自查口径改正**

- `events.prewarm` 原来写「预热之后 `listen` 就都是毫秒级」——测不出来，按上表改成
  「只能搬走一部分」；顺手补进 `events.__all__`（WB 点名：文档里有、`__all__` 里没有）。
- **依赖口径**：以前发版说明里写「轮子零第三方依赖，只需要 comtypes」，而元数据里还有
  `psutil>=5.9`（`uiapi/guard.py` 的崩溃盯守用它）。0.2.32 起统一按元数据说话：装轮子会带上
  `comtypes` 与 `psutil`，安装段的「要求」也按这条改了。

**门禁**：源码树 1548 passed / 30 skipped / 331 subtests，`pyflakes` 干净（生成物按口径排除），干净 venv 冒烟全过。**100% / 125% / 150% 三档各跑一遍全量，三档都是 1543 passed / 28 skipped / 331 subtests（0.2.34 提高到 1545）**（同一批用例、只是系统缩放不同），这条不再只是口头承诺。

### 0.2.31（2026-12-27）

机器终于空下来的那一段，把 0.2.30 的结论全部重测了一遍，并顺手修掉唯一落后项。

**1. 库级同口径 A/B（同进程逐次交替，空载窗口）**

| 项 | 新栈 / 老包 | 判级 |
| --- | --- | --- |
| `children16`（16 个子级各读 1 属性） | **0.77x** | 领先 |
| `rect` | 1.10x | 持平（绝对值差 11 µs） |
| `name` / `control_type` / `children` / `clickable` / `same` / `focused` | 0.98~1.02x | 持平 |
| `find_first_name` | 0.95x | 持平 |
| `from_point` | 1.08x（p25~p75 1.02~1.15，跨 0.3 内） | 不可判 |

`children16` 这条领先不是缓存路，而是走 walker 时的实打实优势：16 个子级逐个读一项
属性，老包每个子级多一次往返。

**2. `rect` 追平：差的不是 UIA 调用，是两段纯 Python**

0.2.30 判级里 `rect` 是唯一落后项（1.13x）。逐段量下来：裸读
`CurrentBoundingRectangle` 与库内 `rect` 之间差 31 µs，全在包装上——

- 通用 `live_value` + `normalize` 的 VARIANT 往返（≈16 µs）；
- 每次现造一个 DPI 上下文管理器，且**每次都重设 `ctypes` 的 argtypes**（≈15 µs）。

三处都改了：argtypes 改 import 时配一次；线程已经是 per-monitor v2 就跳过钉上下文
（判定用 `AreDpiAwarenessContextsEqual`，不能比句柄值——真机 `GetThreadDpiAwarenessContext`
回的是内部句柄，见过 34、24592，跟 -4 根本不等）；无子树缓存时 `rect` 直接读类型化
`CurrentBoundingRectangle`。剩 6 µs，落在判级「持平」区间。

**3. 顺带说清两件以前的模糊结论**

- 桌面名册（31 个窗口读 12 个 name）：新栈 111~114 ms，老包 88 ms，但**同一个脚本
  连跑能差 4 倍**；`FindAll` 与 walker 两条路在本机也只差 2 ms（95.8 vs 97.5）。所以
  名册这一项继续只给复跑脚本 `bench/root_roster_ab.py`，不给倍速。
- 批量属性（21 子级 × 7 属性）空载复测：实时 196~205 ms → 缓存 168~182 ms
  （0.86~0.89x），跨栈老包 194 ms —— 即缓存路比老包快约 13%，实时路与老包持平。

**4. 门禁**

源码树 **1515 passed / 28 skipped / 327 subtests**；`pyflakes spycore` 干净；发布树同步跑通。

**5. 顺手修的一个测试假白**：按图找点的 4 条真机用例在全量跑时偶发失败 —— 别的用例把靶窗
最小化了，`PrintWindow` 拿回全黑图，拿黑图去找按钮必然找不到。现在这类用例先看
`IsIconic` 与截图是否全黑，环境不具备渲染条件就跳过，而不是报一个假失败。

**6. 首次注册要几十秒就明说（真机踩到的坑）**

干净 venv 里首次注册焦点事件，实测竟然卡了 **76 s** 才返回（同一机器平时是 4.7 s，
第二个订阅 6~12 ms）。这不是我们的改动引起的 —— 0.2.30 的轮子同样会卡；是 comtypes 在本进程
现场造事件接口的一次性代价。两件事：

- 新增 ``events.prewarm(timeout=120.0)``：启动时先把这笔代价付掉并记账（返回毫秒数），
  之后 ``listen`` 都是毫秒级；已预热再调只返回上次的值，失败原样往外抛。
- ``listen`` 超时不再丢裸 ``TimeoutError``，改成带指引的 ``UiaError``：写清楚「本进程首次注册
  要现场造接口、常见 4.7 s、最差见过 76 s」，并告诉你放大 ``timeout=`` 或先调 ``prewarm()``。

闸门因此从 1515 变 **1519 passed / 28 skipped**（新增 4 条离线契约：超时改写、别的
错原样透传、prewarm 只计账一次、prewarm 失败不缓存）。

### 0.2.30（2026-12-27）

主题：**批量读属性不要再逐项跨进程**。这是 RPA 里最常见的形状——「把这一层控件都列出来，
看每个是什么」——老包只能 1 + N + 7N 次调用，spycore 现在能压到 1 次。

**1. `children(cached=True)` / `find_all(cached=True)` 的用法写清楚了**

`FindAllBuildCache` 一次调用就把每个子级的 16 项属性一起带回来，之后 `name` / `rect` /
`automation_id` 读的是元素自带缓存，**零跨进程**。以前这个能力在，但文档只说「小规模纯亏」，
没人知道什么时候该用。

同机、同进程、**交错各 10 轮取中位数**（`bench/batch_props_ab.py`）：

| 场景 | 逐项实时 | 一次带回 | 比值 |
| --- | --- | --- | --- |
| 21 个子级 × 7 属性（bulk 靶窗） | 236~283 ms | 186~238 ms | **0.79~0.84×** |
| 5 个子级 × 7 属性（action 靶窗） | 77~82 ms | 74~78 ms | 0.96× |

子级越多、读的属性越多，收益越大；只有一两个子级时基本持平（缓存请求本身也要算一次）。

**2. `quick.root_children(cached=True)`（新增参数）**

桌面名册也能一次带回属性。**本机数字不稳定**（同一脚本连跑，默认路 110~524 ms、缓存路
122~231 ms，机器上同时有别的东西在跑），所以文档里不写「快几倍」，只给复跑脚本
`bench/root_roster_ab.py`；能保证的是口径：`test_roster_cached_live.py` 守着「窗口数、
顺序、name/automation_id 必须与默认路完全一致」。

**3. 一条实测的反例（写下来免得以后又吹）**

`find_first(cached=True)` 顺手读 7 个属性，一开始顺序测量显示 0.85×（快 15%），改成
**交错测量**后变成 0.92~1.19×——顺序测量把冷启动算到了先跑的那条路上。也就是说：
**单个元素 + 少量属性，缓存路没有稳定优势**（`FindFirstBuildCache` 的额外成本 ≈ 那几次
属性读），别为了「感觉快」给单点查找加 `cached=True`。

**4. 桌面根会整体失效：重取一次，不静默降级**

干净 venv 冒烟真机踩到：窗口正在创建/销毁的那一瞬，`root_children(cached=True)`
抛 `UiaStale`（0x80040201）。库里的处理是——清掉进程内缓存的桌面根、**重取一次
再试一次**；仍然失败就往外抛。**不做静默降级成实时路**，否则你以为走了缓存，
其实每次都在逐项跨进程。`test_root_children_retry.py` 四条离线用例钉住这个语义
（重试一次 / 第二次仍失效则抛 / 实时路不重试 / `cached=False` 原样透传）。

**5. 事件注册冷启动：默认上限 10 s → 30 s**

真机在干净 venv 里反复冒烟发现：同一进程里**第一次** `bus.listen(...)` 要现场
生成 comtypes 类型库，机器被别的重活抢满时会跑到 10 s 以上，被 10 s 默认值误报成
「事件线程挂了」（`TimeoutError`），而同进程第二次只要 6~12 ms。
`EventBus(ready_timeout=30)` / `listen(timeout=30)` / `_submit(timeout=30)` 都改成
30 s，docstring 里写明「这是注册等待，不是等事件」；仍然超时就照原来的方式抛，
不吞。

**6. 门禁**

源码树收集用例 1528 → **1535**（新增 3 条名册 + 4 条失效重试用例）；通过数随现场可观测性浮动（实测两轮
1474~1484 passed / 57~30 skipped，差值全是需要真实窗口可见的 live 用例按条件跳过），
`326 subtests` 全过；`pyflakes spycore` 干净；发布树同步跑通。

### 0.2.29（2026-12-27）

主题：把老包**根本没有**的两块能力补上——事件订阅、按图找点。这两块不参与「比老包快」，
它们是「老包做不到」；能对表的部分仍是 0.2.7 起那张常用 API 表，本版所有已对表项耗时不变。

**1. 事件订阅（`spycore.uiapp.events`，新模块）**

专用 STA 线程 + `MsgWaitForMultipleObjects` 消息泵，comtypes 实现四类回调
（焦点 / Invoke / 属性变化 / 结构变化）。对外 `EventBus.listen()` → `Subscription`
（`get` / `drain` / `close` / `received` / `dropped` / `errors`），外加 `wait_for()`、
`EVENT_IDS`（30 项，逐个与 UIAutomationClient 常量对过）、`ALIASES`。

真实数字（`bench/events_probe.py`，数字落 `events_probe.json`）：
`AddFocusChangedEventHandler` 注册 **363 ms** / 退订 6.3 ms；窗口级 Invoke 2.8 ms、
结构 1.5 ms、属性 1.7 ms；焦点投递延迟 **12.3 ms**；连发 10 次聚焦**只收到 1 条**
（UIA 合并事件）；不泵消息只收到注册瞬间那 1 条。

如实写进文档的三条限制：焦点事件是**全局**的（`target` 必须 `None`）；事件会合并，
**条数不能当次数**；WinForms 走 MSAA 桥**只上报焦点、不来 Invoke 事件**。

测试：`tests/test_events_offline.py` 23 条（离线）+ `tests/test_events_live.py` 6 条（真机）。

**2. 按图找点（`capture.Template` / `find_image` / `find_anywhere`）**

纯 Python 逐像素容差匹配，**零依赖**（不引 Pillow / OpenCV / numpy）。4 个锚点先筛、
再全块比、最后 NMS 去重叠；`Template` 支持从截图抠、从字节建、BMP 存读往返。

实测：420×220 窗口里找 160×32 模板 **16 ms**、score 1.0000、误差 ≤1px；整屏
3840×1080 逐像素 **1.05 s**、`step=4` 69 ms（但只对齐整数倍位置）。所以文档明确写
「优先给 `region`」，不吹整屏。

同时补了 `Shot.crop(rect)`、`find_image(max_candidates=64)`（最坏耗时有上界）。

测试：`tests/test_template_match.py` 17 条（离线）+ `tests/test_template_live.py` 4 条（真机）。

**3. 门禁**

源码树全量 `1442 → 1498 passed / 30 skipped / 325 subtests`；`pyflakes spycore` 干净；发布树独立测试同步补齐。

### 0.2.28（2026-12-27）

主题：把「坐标口径」「判级语义」「硬截止」「分发」四件事一次做齐，此版之后
所有对外坐标都是物理像素。

**1. 坐标口径统一：非 100% 缩放下也不再偏**

以前 UIA 矩形与 `GetCursorPos` 读什么坐标，取决于**调用线程的 DPI 感知级别**：
不感知的线程在 125% 缩放下读到逻辑矩形（1.25 倍偏小），而 `SetCursorPos` 收物理
像素。现在 `Element.rect`、`clickable_point`、`input.cursor_pos`、`pixel_color`、
`capture.grab`、`quick.element_from_point` 六个入口在读/写坐标时临时钉 per-monitor
DPI，读完还原。代价实测 **2.3µs**（一次 `rect` 读约 0.12ms，占 2%）。

探针：`python bench/dpi_coords.py [none|unaware|permonitor]`。96 DPI 下三种模式
结果全等（只说明没回归）；系统缩放到 125% 再跑一次才有信号 —— Windows 没有公开
API 改每显示器缩放，本机改不动，所以留探针而不是留结论。

**2. `E_ACCESSDENIED` 不再一律判「元素没了」**

关窗后 provider 回 `E_ACCESSDENIED`，真权限问题也回同一个码。以前「二次探测也
失败就判 `UiaStale`」，会把 UIPI 拦住的受保护进程报成元素消失，调用方按失效分支
重试就一直打转。现在的判据按证据强度排序：缓存里有 ProcessId → 直接问系统进程
还在不在；没有 → 探针能读通就是在跑；探针也回 `E_ACCESSDENIED` → 看**这个元素
以前读到过没有**（读到过 = 刚关窗，判失效；从来没读到 = 按权限报）。

**3. `find_first(cached=True)` 会用缓存复核命中条件**

provider 有把 Name 条件处理得不一样的宿主。复核只用**已经在手里的**缓存属性，
零额外往返；不符就按「没找到」返回 `None` 并给一条 `RuntimeWarning` —— 把不匹配
的元素交出去，上层就会去点错控件，那比「没找到」危险。

**4. `wait.run_with_deadline()`：调用方视角的硬截止**

`wait_until` 的 `timeout` 是**软**预算，只控制「我什么时候不再等」。实测同一台
机器 426 节点整树搜索 1.235s，预算 0.05s 的硬截止在 **0.052s** 返回。代价写在
docstring 里：后台那次 COM 调用不可取消；`call` 必须自带 `thread_runtime()`，
不能闭包捕获调用方的 `Element`；动作类不要用它包。

**5. 分发：CI + `py.typed` + 完整元数据**

- `.github/workflows/tests.yml` 已写好（Windows runner 上跑 pyflakes、pytest
  3.11/3.13 排除需靶窗的 `*_live.py`、`build` + `twine check` 并断言轮子里有
  `py.typed` 与 `LICENSE`），但**还没推到仓库**：GitHub 拒绝 `.github/workflows/**`
  的推送，除非令牌带 `workflow` 作用域，手上的经典 PAT 只有 `repo`。换令牌后
  跑一次同步+推送即生效，届时 README 顶部再挂 CI 徽章。
- `spycore/py.typed`（PEP 561），`[tool.setuptools.package-data]` 确保它进轮子
- `[project.urls]` 补 Homepage / Repository / Issues / Changelog，classifiers 补
  Windows 10/11、Python 3.10–3.13、`Typing :: Typed`、`Topic :: User Interfaces`
- **PyPI 仍未上传**：手上只有 GitHub 令牌，没有 PyPI 账号/token。流程已备好
  （`python -m build --wheel` → `twine check` → `twine upload`），拿到 token 即发。

### 0.2.27（2026-12-27）

主题：常用操作再逐个过一遍（新增 `bench/micro_common.py`），顺手修掉一个易用性坑。

**1. `element.pattern()` 收名字了，拼错会告诉你可用名**

```python
btn.pattern('Invoke')      # 0.2.27 起可用；以前 str 直接被丢给 comtypes
btn.pattern(10000)         # int 照旧，同一个缓存槽
```

0.2.26 及以前传名字报的是 `argument 1: TypeError: 'str' object cannot be
interpreted as an integer` —— 跟「名字对不对」毫无关系。现在名字走 `pattern_id()`
翻译，拼错抛 `UiaError` 并列出可用名，且**不去撞那次注定失败的跨进程往返**。

**2. 常用 7 项的同口径账（`bench/micro_common.py`）**

| 项 | 本层 ms | 老包 ms | 比值 |
|---|---|---|---|
| `name` 单属性读 | 0.117 | 0.130 | 0.90 |
| `rect` 单属性读 | 0.117 | 0.112 | 1.04 |
| 取 Pattern（Invoke） | 0.001 | 0.173 | **0.006** |
| `children()`（5 个） | 11.32 | 10.93 | 1.03 |
| `element_from_point` | 4.21 | 3.27 | 1.29（跨进程噪声） |
| 点框 + 键入 10 字符 | 4.60 | 217.11 | **0.02** |
| 截图（同矩形 160×32） | 16.60 | 16.56 | 1.00 |

取 Pattern 快 170× 是因为结果记在元素上（同控件重复要同一个 Pattern 是常态）；
键入快 47× 是老包每字符硬睡 0.01 s。

**3. 两条口径陷阱（都写进脚本注释了）**

- `from_point` 的 1.29× 是**跨进程噪声**：两栈各自 `CoInitializeEx` 的套间不同，
  跨套间调用要过代理。同进程交替是 0.98×（`bench/api_ab_sameproc.py` 早有同一结论）。
  **判短板只看同进程，跨进程只看趋势。**
- 第一版拿**全屏**截图和**控件矩形**截图比，得出 4.15×「更慢」，是假的。
  改成同矩形后 1.00×。**比截图必须同矩形。**

**4. 测试护栏：版本过渡期不再要求入口「有且只有一个」**

`test_package_boundary` 原本断言入口文件只能有一个，V155/V156 并存时直接红。
改成「每一个入口都必须是薄壳」（不含 `class ComWorker`、不含 `COINIT_STA = 2`），
守的还是那条真不变量，不再被版本号牵着走。

### 0.2.26（2026-12-27）

主题：**坐标点击的落点精度**（一个真 bug），以及把冷启动、导入、动作三段的同口径数据补上。

**1. 坐标点击以前会偏 0~3 像素，现在像素级精确**

`SendInput` 的 `MOUSEEVENTF_ABSOLUTE` 要把像素换算成 0~65535 的比例，在 3840×1080
双屏虚拟桌面上这个换算是**系统性偏移**的。2026-12-27 逐点标定（6 个采样点 × 5 次）：

| 定位方式 | 精确命中 | 单次耗时 |
|---|---|---|
| `SendInput` 绝对坐标（0.2.25 及以前） | **2/6** | 0.86~3.38 ms |
| `SetCursorPos`（0.2.26 起默认） | **6/6** | 0.93~1.33 ms |

典型症状：点 168 落在 167、点 1919 落在 1920，点 100 与 1920 一列干脆不中 —— 点 1 px 宽的
树分隔条、单像素边框会**点空而且不报错**。`move_to()` 现在默认走 `SetCursorPos`：

```python
input.move_to(168, 163)        # 精确落点（0.2.26 起）
input.move_to(168, 163, raw=True)   # 仍要 SendInput 绝对坐标（Raw Input 场景）时显式声明
```

`raw=True` 保留旧路的唯一理由是：少数游戏/驱动级钩子只认 `SendInput` 产生的输入流，
`SetCursorPos` 不进 Raw Input。代价就是上面那 0~3 px。拟人轨迹（`human_like()`）的每一步
走同一处，因此也一并对齐；`click()` 的按键事件本身不带坐标（`dx/dy` 只在带 `MOVE` 标志
时才有意义），这点不变。

同一动作的端到端对照（移动光标 + 点中按钮 + 计数推进 1）：本层 **2.08~6.5 ms**，
老包 `Control.Click(waitTime=0)` **197.73 ms**（差在它逐段挪光标再硬等 0.05 s）。

**2. 冷启动与导入：把数摆出来**

干净 venv 对比（`venv-spycore-0225` 装 0.2.25 轮子 vs `venv-orig` 装 `uiautomation 2.0.29`），
两栈交替各 5 次取中位，含本层主动付的 `warmup()` 54.5 ms：

| 阶段 | 本层 | 老包 | 比值 |
|---|---|---|---|
| `import` | 159.6 ms | 188.8 ms | **0.85** |
| 找顶层窗口 | 6.0 ms | 62.7 ms | **0.10** |
| 找子控件 | 5.3 ms | 5.8 ms | 0.91 |
| 栈内合计 | 299.0 ms | 326.2 ms | **0.92** |
| 整进程墙钟（体感冷启动） | 426.5 ms | 448.0 ms | **0.95** |

找窗口快 10 倍的原因很直白：老包 `WindowControl(searchDepth=1, Name=...)` 走的是通用
逐窗搜索，本层走 `FindWindowW` 快路。`warmup()` 那 54.5 ms 是**自愿**付的（多线程并发前
先绑类型库，避免首轮撞车），单线程一次性脚本可以省掉。

**3. 动作层：小样本会造出「假落后」**

`bench/action_latency.py` 每个场景只有 8 个样本，`invoke_verify.call_ms` 一度给出
new 1.394 vs old 1.031（1.35×，像落后 35%）。改用 120 次 × 3 轮交替后回到
**new 1.495 vs old 1.512 = 0.99×（持平）**。所以那张表只适合看量级与有无，
别拿单场景 8 样本下「谁慢」的判词。

### 0.2.25（2026-12-27）

来源：第三方第六份独立复核（0.2.24，阻断 0 / 严重 0 / 建议 5）。五条里两条是真 bug/真开销，
三条是口径与可用性。

**1. 控件类型写错，现在每个入口都会报错（复核建议-①）**

`control_type_id()` 对未知名字**返回 0 而不抛**（老包抛 `KeyError`）。0.2.24 只在
`locator.level_of()` 里判了一次零，结果 `parse` 那条路照样静默给出 `Level(type=0)` ——
条件被悄悄丢掉，搜出来一堆无关元素。判零已下沉到 `_as_type_id()`（所有入口的公共咽喉）：

```python
locator.level_of(control_type='NoSuchType')      # LocatorError
locator.parse([('Control', {'ControlType': 'NoSuchType'})])   # LocatorError（0.2.24 是静默 0）
win.find_first(control_type='NoSuchType')        # UiaError（0.2.24 是裸 COMError 参数错误）
```

顺带把 `Element` 的条件构造统一翻译：传字符串 `'Button'` 会自己解析成 50000，拼错就抛
`UiaError`。以前把 `0` 塞进 `property_condition` 会让 provider 回 `E_INVALIDARG`，调用方
看到的是「参数错误」，跟「类型名写错」毫无关系。

**2. `find_top_window` 快路不再重复读句柄（复核建议-②）**

复核在自建 Win32 HWND Proxy 靶窗上量到：默认 dict 比 `as_element=True` 慢 **2.206×**
（230.43 ms vs 104.63 ms，那个 provider 单次属性读约 20 ms）。原因之一是快路**已经知道
句柄**（`FindWindowW` 拿的），却又让 provider 读了一次 `NativeWindowHandle`。现在把已知
句柄直接复用：

```python
data = quick.find_top_window('资源监视器')   # hwnd 来自 Win32，不再多读一次属性
```

剩下 2.2× 差距的本质是「`identify()` 要读 5 个属性」—— 那是「要数据」的固有成本。原生
provider 上单次读约 0.15 ms，这点差别可以忽略；要省就选 `as_element=True`，要跨线程就用 dict。

**3. 连续滚轮 / 连续 `WM_MOUSEMOVE` 会被 Win32 合并（复核建议-⑤）**

实测：无间隔连发 `wheel(-1)` + `wheel(2)`，目标窗口只收到一条 `WHEEL delta=120`
（`-120+240`）；`drag(steps=8)` 无间隔发 8 段，目标只收到 2~3 条 `WM_MOUSEMOVE`。
这是消息队列在合成同向事件，不是本层丢包。`drag` 因此新增 `step_delay`：

```python
input.wheel(-1); time.sleep(0.02); input.wheel(-1)      # 要逐格就自己间隔
input.drag(a, b, steps=12, step_delay=0.015)            # 要逐段轨迹就给步进延时
```

默认 `step_delay=0`（一点不睡）：速度留给调用方决定，本层不偷偷加延迟。

**4. 两条只改文档（复核建议-③④）**

- `as_element=True`：主线程没写 `with com_apartment()` 也能拿到活元素并读属性（隐式套间够用），
  但**不要跨线程复用**——跨线程只会得到一条 `RuntimeWarning`（0.2.3 的护栏），值对不对
  取决于隐式 marshaling，别赌。`MIGRATION.md` 同步。
- `wait` 的 `timeout` 依然**不是硬截止**：预算 0.6 s 实测等 1.063 s，预算 0.8 s 曾等出
  6.029 s（时间花在单次 COM 调用内部，Python 侧打断不了）。要硬截止请在外面套线程/进程。

门禁：`1402 → 1417 passed`、`29 skipped`、`323 subtests`（新增 15 条单测），`pyflakes` 干净。

### 0.2.24（2026-12-27）

来源：第三方第五份独立复核（0.2.22，阻断 0 / 严重 0 / 建议 5）。这一版把五条建议全部落地，
其中两条改了对外行为，其余是口径修正。

**1. `wait.window` 默认 `interval` 0.05 → 0.2**

复核实测：预算 1.2 s，实际等了 1.598 s / 轮询 2 次。根因不是「轮询太密」，而是**单次
`FindFirst(Descendants)` 本身就要 1.2~1.6 s**（桌面窗口多时全桌面枚举）。所以：

- 默认间隔改 0.2 —— 窗口真会弹时第一次就命中，代价不变；不会弹时少白跑几十次全桌面枚举。
- docstring 写清一件事：**`timeout` 只控制「要不要再探一次」，不中断已经发出去的查找**。
  预算 0.8 s 实测等出 6.0 s 是正常的（那 6 s 花在单次 COM 调用内部）。本层不假装能硬截止。

**2. 窗口入口统一：`find_top_window` 补 `hwnd` + `as_element`**

```python
data = quick.find_top_window('资源监视器')          # {type,name,aid,class_name,runtime_id,hwnd}
el   = quick.find_top_window('资源监视器', as_element=True)   # 与 quick.window 同一个元素
```

- `hwnd` 是新增键：拿到窗口常要按句柄截图/置前/传给别人，没有它得再找一遍（多一次 UIA 往返）。
- `as_element=True` 与 `quick.window` 完全同一条实现，两个入口不再分叉：**要数据用前者默认，
  要活元素用后者**。`as_element=True` 必须在调用方线程的 COM 上下文里调（本函数刻意不自建
  临时套间——那样返回的元素一出 `with` 就废）。
- `identify()` 本身**没**加 `hwnd`：它是公共「纯身份数据」口径，不替所有调用方多读一次
  `NativeWindowHandle`。

**3. `locator.find_one` 支持直接给条件（老包 `SearchControl` 的对应物）**

```python
from spycore.uiapp import locator

locator.find_one(win, name='保存', found_index=2)
locator.find_one(win, sub_name='确定', depth=1)
locator.find_one(win, regex_name=r'^确定$', found_index=-1)
```

按复核建议，`SubName` / `RegexName` / `foundIndex` **没有**并进 `find_first` —— 它们下推不了，
并进去会毁掉「`find_first` = 一次 `FindFirst`」这条被 0.2.18 校准过的性能口径。做法是独立入口，
内部复用 `locator` 已有的 `Level` / `matches` / `_pick` 语义：

| 条件 | 代价 |
|---|---|
| 精确条件 + `found_index=1` | 一次 `FindFirst` 往返，与 `find_first` 同价 |
| 给 `sub_name` / `regex_name` / `found_index!=1` | 必然整批拉回（`find_all`）再本地筛，代价高一档 |

顺带修一个静默坑：`control_type_id()` 对未知类型名**返回 0 而不是抛**，老包是 `KeyError`。
现在 `locator.level_of(control_type='NoSuchType')` 明确抛 `LocatorError` —— 否则条件被悄悄丢掉，
搜出来的东西跟要求无关。

**4. 三处口径修正（复核建议-②③④）**

- README 主表「按标题拿窗口」还停在 0.2.19 之前的 `FindFirst(Children)` 口径（10.6 ms），
  已改成「先走 Win32 句柄快路 1.3~1.8 ms」。
- 导航反例标明 **provider 相关性**：我们机上 WinForms 是「`last_child` 慢 3×」，复核机上自建
  Win32 HWND Proxy 靶窗正好相反（`last_child` 161.6 ms vs `children()[-1]` 2533.6 ms，快 15.7×）。
  所以「要末子用 `children()[-1]`」是 WinForms 场景建议，不是普遍规律 —— 该按目标程序的
  provider 各测一次再定。
- `is_data_valid_for_form` 补口径：**只有读不到（NULL）才回 `True`**，provider 明确返回 `False`
  照报 `False`；普通 Button 回 `False` 只说明「它不是表单字段」，不是校验失败。
- 对外引述的功能提交是 `21ca2ace`（0.2.22），不是之后那个只动 bench 与发布脚本的 `a6cbe85`。

门禁：`1369 → 1402 passed`、`29 skipped`、`323 subtests`（新增 33 条：24 条单测 + 9 条真机），
`pyflakes spycore` 干净；发布树独立跑全绿。

### 0.2.23（2026-12-26）

老包只有「点一下、敲键盘」：鼠标中键、滚轮、拖放、取色、截图都没有，用的人自己
拼 `pyautogui` / `PIL.ImageGrab`，多装两三个依赖还得自己管 DPI。这一版把这层补齐，
**仍然只依赖 ctypes**。

```python
from spycore.uiapp import input, capture

input.click(400, 300, button='middle')        # 中键（关标签页、CAD 平移）
input.wheel(-3)                               # 向下滚 3 格（负值，一格 120）
input.wheel(2, x=400, y=300)                  # 先移到该点再滚（不给坐标就不动光标）
input.wheel(1, horizontal=True)               # 横向滚（表格横滚、触摸板左右滑）
input.drag((100, 100), (600, 500), steps=20)   # 拖放：按下 → 分步移动 → 抬起
input.pixel_color(960, 540)                    # (r, g, b)；屏幕外返回 None

shot = capture.grab((0, 0, 1920, 1080))       # 截屏幕一块
shot = capture.grab()                         # 截整块虚拟桌面（多屏一起）
shot = capture.grab_window(win)                # 截窗口，被遮住也拿得到内容
shot.pixel(10, 20)                             # 图内坐标取色 (r, g, b)
shot.color_at(970, 560)                        # 屏幕坐标取色
capture.save_bmp(shot, r'D:\DoubaoOut\evidence.bmp')
```

几条口径，都是实测：

| 口径 | 结果 | 说明 |
|---|---|---|
| `drag` 的「抬起」 | **必定发出** | `finally` 里补发；中途移动炸了也不会让系统停在「左键按住」 |
| `wheel` 负值 | 补码写 `mouseData` | 不 `& 0xFFFFFFFF` 的话 ctypes 直接抛，向下滚永远用不了 |
| `grab` vs `pixel_color` | 三个采样点逐点一致 | 两条取色路径对得上，说明颜色没串通道 |
| `grab_window` | 420×220 窗口 **33.4 ms** | 被遮挡有效；最小化时部分窗口返回全黑（provider 不画），本函数不替你还原窗口 |
| `grab` 同尺寸 | **33.3 ms** | 与 `PrintWindow` 基本同价，都受 GDI 整块拷贝限制 |
| `pixel_color` | 2.7 ~ 34 ms | 测量时本机另有一路训练任务在跑，按上界看 |
| `save_bmp` | 24 位无压缩，**不依赖 Pillow** | 每行 4 字节对齐、底行在前、BGR 通道 |

> 一个被测试当场抓住的真 bug：第一版 `bmp_bytes` 通道写成了 RGB，存出来的图红蓝
> 互换。单测 `test_bottom_row_written_first_bgr_order` 把「底行在前 + BGR」两件事
> 钉死，以后再动这块会立刻红。

门禁：`1369 passed / 29 skipped / 323 subtests`（新增 21 条单测）、`pyflakes spycore` 干净。

### 0.2.22（2026-12-26）

按第三方独立复核（2026-12-26 那份，0 阻断 / 0 严重 / 4 建议）里「普通使用者最先撞上的缺口」补三组能力。
三组都是**新增**，老调用零改动。

**1. 带超时轮询的查找：`wait.find_first` / `wait.window`**

老包有 `control.Exists(maxSearchSeconds, searchIntervalSeconds)`，我们此前只有「等一个**已有**元素」的
`wait_exists` —— 想等「某个还没出现的控件」得自己 `while True: sleep()`。现在：

```python
edit = wait.find_first(dlg, 3.0, automation_id='EDT')       # 命中就返回元素本身
dlg  = wait.window('另存为', 3.0)                            # 等新窗口弹出
```

- **命中返回元素**，不是 True：不用再按同一串条件回头找一次（那时界面可能已经变了）。
- 条件原样转发给 `find_first`（`name` / `class_name` / `automation_id` / `control_type`）；
  `depth` / `scope` **显式给才转发**，不改写 `find_first` 的默认语义。
- 超时消息带条件与**轮询次数**：`等待控件出现（name='就绪'）超时：实际等 3.002s（预算 3s）/ 轮询 61 次未成立`——
  一眼能分清「等太短」还是「目标没反应」。
- `wait.window` 的代价**不对称**（0.2.22 实测）：`FindWindowW` 找得到句柄时一次 1~2 ms；
  找不到时要退去枚举整个桌面顶层窗口，同一函数实测 **85 ms ~ 1.7 s**（随桌面窗口数与负载起伏，跨运行差 20×）。
  所以窗口真会弹时第一次探到就返回、只付毫秒级；窗口不会弹时 `timeout=5 / interval=0.05` 会白跑几十次全桌面枚举 ——
  `interval` 给 0.2~0.5 更合适。标题按完全相等匹配。

**2. 导航三兄弟：`last_child()` / `next_sibling()` / `previous_sibling()`**

老包有 `GetLastChildControl` / `GetNextSiblingControl` / `GetPreviousSiblingControl`，我们只有
`first_child()` / `parent()`。现在补齐，都走 **raw 视图** walker、都只问一个、NULL 指针一律当「没有」。

**实测过、如实说**（批量靶 21 个直接子级，本机 WinForms）：

| 做法 | 中位 |
|---|---|
| `next_sibling()` 走一步 | **1.4 ms** |
| `children()[1]` 整批再取 | 33.0 ms |
| `last_child()` 走一步 | **100.5 ms** |
| `children()[-1]` 整批再取 | **33.2 ms** |

也就是说：**兄弟导航快 24×，末子导航反而慢 3×** —— WinForms 的 provider 在
`GetLastChildElement` 内部正是把子级枚举了一遍，还多付一次代理映射。`last_child()` 留着是为了
语义完整（要不回整批时也能取到最后一项），**不是**为了快；WinForms 上要末子请仍用 `children()[-1]`。

> **这是 provider 相关结论，不是普遍规律**（第三方复核 0.2.22 实测反例）：自建 Win32
> HWND Proxy 靶窗上方向正好相反 —— `last_child()` 161.6 ms、`children()[-1]` 2533.6 ms
> （`last_child` 快 15.7×）。同一份代码，WinForms 走「枚举整批 + 代理映射」，HWND Proxy
> 走逐个子级封送，贵的那个就换了人。所以：**末子/兄弟导航该不该用，按目标程序的 provider
> 试一次再定**，别照抄别人的倍数。docstring 里写的是 WinForms 场景。

**3. 11 个常用但此前没暴露的属性**

`is_password` / `is_content_element` / `is_data_valid_for_form` / `is_required_for_form` /
`item_status` / `item_type` / `orientation` / `culture` / `provider_description` /
`aria_role` / `aria_properties`。

- **不进那 16 项缓存请求**：那 16 项是缓存请求、基准、测试的共同前提，改要评审；而且实测多加一项
  缓存属性会按节点数线性变贵（`localized_control_type` 在 5400 节点上单项 +1295 ms）。
  这 11 项按需现取，本机实测**单项 0.10~0.15 ms**（`provider_description` 最贵 0.154 ms）。
- 读不到（NULL 指针）返回**安全空值**而不是抛：布尔按各自语义给默认，文本给 `''`，枚举给 `0`。
- **`is_data_valid_for_form` 的口径要读清**：只有「**读不到**」（NULL 指针）才回 `True`（不冤判
  表单非法）；provider **明确返回 `False`** 时照报 `False`。普通 Button 这类非表单控件本来就会
  回 `False`，调用方别把它当「表单校验失败」——那只是「它不是表单字段」。
- `is_password` 单独强调：**自动化第一步就该问它**，否则读出来的值会被原样写进日志/报告。

门禁：`pytest tests` **1340 passed / 29 skipped / 323 subtests passed**（比 0.2.21 的 1309 多 31 条：
`tests/test_wait_search_nav.py` 20 条、`tests/test_nav_props_live.py` 11 条），`pyflakes spycore` 干净。
真机核对：`tests/test_nav_props_live.py` 11 条在批量靶（426 元素）上全绿，
`last_child() == children()[-1]`、`next_sibling() == children()[1]` 用 `same()` 交叉验证过。

### 0.2.21（2026-12-26）

三件事：修一个**版本号会报错版本**的真事故、补一份迁移指南、把 `find_first` 的裁剪改成命中即停。

**1. `__version__` 优先 `*.dist-info`**（真事故，不是假想）：干净 venv 里装的是 0.2.20 轮子，
但从源码目录起进程时 `__version__` 报 **0.2.18**。原因不是轮子，是源码树旁边残留的
`spycore.egg-info`（上一次构建写的旧版本）以「当前目录」的形式混进 `sys.path`，被
`importlib.metadata` 当成一个发行版先找到。现在规则写死：**有 `dist-info` 就听 `dist-info`，
只有 `egg-info`（`pip install -e .`）才退回去**，两者都没有才是 `0.0.0+source`。
源码树里那个残留 `spycore.egg-info` 已删。

**2. 新增 [`MIGRATION.md`](MIGRATION.md)**：从 `uiautomation` 迁过来的逐条对照（拿窗口 /
找控件 / 读属性 / 动手 / 线程与 COM）。配 `tests/test_migration_doc.py` 校验：文档里出现的
每个 `quick.*` / `actions.*` / `input.*` / `ctrl.*` 符号都必须真的存在，写错就红——
文档写错 API 名比没文档更糟。

**3. `find_first(depth>=2)` 命中即停**：原来是「把整批命中都裁一遍再取首项」，
400 个命中就是 400 次父链往返。改成逐个判层、第一个在范围内就返回（有单测钉住
「只走必要的那几跳」）。

门禁：`pytest tests` **1309 passed / 29 skipped / 323 subtests passed**
（比 0.2.20 的 1299 多 10 条：`tests/test_version_meta.py` 5 条、`tests/test_migration_doc.py` 3 条、
`tests/test_find_depth.py` 2 条早退用例）。

### 0.2.20（2026-12-26）

补齐与老包 ``searchDepth`` 对等的能力：`find_all` / `find_first` 支持 `depth`。
不传 `depth` 的老调用零影响（`scope` 默认值不变，有单测钉住）。

```python
win.find_all(control_type=control_type_id('Group'), depth=1)   # 只看直接子级
win.find_first(depth=1, automation_id='BTN')                    # 等价于老的 searchDepth=1
```

两条实现路径，代价完全不同，别混着用：

- `depth=1` → 直接换成 `scope=Children`，provider 只吐一层，**不做任何裁剪**。
- `depth>=2` → 仍发 `Descendants`，再按**父链**裁剪（每命中一项、每层一次跨进程调用）。
  这是**正确性过滤，不是加速器**：命中面大时反而更贵。

真机实测（WinForms 批量靶，426 个元素，20 GroupBox × 20 Label）：

| 调用 | 结果数 | 耗时 |
|---|---|---|
| `find_all(control_type=Group)` | 20 | 1698 ms |
| `find_all(control_type=Group, depth=1)` | 20 | **87.8 ms**（19×） |
| `find_all(control_type=Group, depth=2)` | 20 | 1590 ms |
| `find_all(control_type=Text)` | 400 | 1510 ms |
| `find_all(control_type=Text, depth=1)` | **0**（Label 不是直接子级） | **47.5 ms** |
| `find_all(control_type=Text, depth=2)` | 400 | 2521 ms（比不裁还慢） |
| `find_first(depth=1, control_type=Text)` | `None` | — |

结论：**`depth=1` 是真提速（大树上十几倍），`depth>=2` 只买语义不买速度。**
`depth` 传 0 / 负数 / 浮点 / 字符串 / `True` 一律在发查找之前抛 `ValueError`。

门禁：`pytest tests` 新增 `tests/test_find_depth.py`（15 条，含「depth=1 一次父链都没走」
「非法 depth 一次查找都没发」）与 `tests/test_find_depth_live.py`（4 条，靶窗不在自动 SKIP）。

### 0.2.19（2026-12-26）

两处**运行时**改动，都针对「每个脚本都要付一次」的固定成本。

- **导入瘦身**：`__version__` 改成 PEP 562 懒加载，不再在模块顶层
  `from importlib.metadata import version`。原口径实测 `import spycore.uiapp.quick`
  总计 **806.7 ms**，其中 `importlib.metadata` 占 **360.9 ms**、其 `_adapters` 占
  107.9 ms —— 只为读一个版本号字符串，却要拉起 `email` / `zipfile` / `csv` 一串。
  改后 `import spycore.uiapp.quick` 不再把 `importlib.metadata` 装进 `sys.modules`，
  与老包 `uiautomation` 交替采样 10 轮：**中位 1.07×、最小 0.97×**（改前同口径
  曾测到 1.46× 慢）。取 `spycore.__version__` 时才付那 360 ms，且只付一次。
- **窗口定位快路**：`quick.window()` / `quick.find_top_window()` 先问 Win32
  `FindWindowW(None, title)` 拿句柄，再 `ElementFromHandle` 一次；句柄拿不到、
  或拿到元素的 `name` 与要求不等，才退回 `FindFirst(Children)`。本机实测
  **27.4 → 1.27 ms**（`quick.window`，「资源监视器」）、**46.9 → 1.96 ms**
  （`find_top_window`）。`name` 必须核对——Win32 标题与 UIA `Name` 不是同一份数据，
  不核对就会把「标题像但名字不同」的窗口当命中返回。

### 0.2.19 起：场景级对表（`bench/scenarios.py`）

`api_ab_sameproc.py` 量的是**单次 API**，结论是常用读取类持平。但真实脚本是串起来的：
拿窗口 → 读一批属性 → 按名字找控件 → 点它 → 填值。串起来是不是也持平，得按场景量。
新增 `bench/scenarios.py`（同进程交替采样）与 `bench/bulk_target.ps1`（426 个控件的
批量靶），判级写死：**≤0.95 我们快 / ≥1.05 我们慢 / 中间持平**，不许拿噪声当卖点。

| 场景 | 做的事 | new/old | 判级 |
|---|---|---|---|
| `probe_window` | 按标题拿窗口 + 读 name/class/rect | **0.08×~0.37×** | 我们快 |
| `read_kids` | 读全部直接子级 name | 0.97×~1.11× | 持平 |
| `find_name` | 按名字找按钮（两边都逼真搜） | 0.88×~1.13× | 持平 |
| `click_invoke` | 找按钮 + Invoke 点击（老包 `waitTime=0`） | 0.93×~0.94× | 我们快 |
| `click_physical` | 找按钮 + 物理点击 | **0.19×~0.22×** | 我们快 |
| `set_edit` | 找输入框 + `SetValue` | **0.03×** | 我们快 |
| `bulk_live` | 426 元素整窗取 name/type/rect | 1.00× | 持平 |
| `bulk_cached` | 同上走缓存档 | 1.02× | 持平 |

三条结论，一条比一条不客气：

1. **动作层与窗口定位是真领先**：物理点击 4~5×、`SetValue` 30×（老包 `SetValue`
   默认 `waitTime=0.5`）、拿窗口 3~12×。这些是设计差（我们不夹睡眠、不进桌面搜索），
   不是封装薄。
2. **读取类就是持平**，单次调用贴着 provider 地板，别再指望这里出数字。
3. **缓存档在 WinForms 上没用**：`descendants(cached=True)` 1759 ms vs 逐读 1657 ms
   —— 该项 provider 并不因 `FindAllBuildCache` 少算属性。「一次 FindAll 带 16 属性
   就一定更快」是错的，别再当卖点，只在实测赢的 provider 上用它。

> 口径说明：这一批数字在与第三方复核**并行**（CPU 82~100%）的机器上采，比值为交替
> 采样（双方同受干扰），绝对值只能当上界看。空载复测等第三方复核退出后补（见 0.2.20 节）。

门禁：`pytest tests` **1278 passed / 29 skipped / 323 subtests**（新增 14 条：
`tests/test_import_cost.py` 6 条钉「导入不拉 importlib.metadata」，`tests/test_window_fastpath.py`
8 条钉窗口快路与三条退回条件）、`pyflakes spycore` 干净。

### 0.2.18（2026-12-26）

只动文档与基准件，运行时零改动。

- **基准扩表**：`bench/api_ab_sameproc.py` 从 4 项扩到 10 项，把常用读取类（子级、单属性、
  按名字找）纳入同进程交替口径；新增 `old_kids16()` 作为 `children(cached=True)` 的对等件。
- **修掉一个测量口径错误**：初版把老包 `Control(Name=)` 当「搜索」计时，得出 285×，
  实际它只构造惰性对象（1.3 µs）。改成两边都逼到真搜后是 **1.03×**。
- **README**：补「0.2.18 起：常用读取类也进同一张表」一节与「测量陷阱：老包的
  `Control(Name=)` 当场不搜索」，并写明单次调用**1.0 上下就是上限**、批量路径才是差距来源。

门禁：`pytest tests` 1264 passed / 29 skipped / 323 subtests、`pyflakes spycore` 干净、
`bench/api_tour.py` 104 项 FAIL 0。

### 0.2.17（2026-12-26）

按第三方（WorkBuddy，对 **0.2.15 轮子**另建干净 venv、自写 Win32 靶窗与探针，
明确未复用本院基线）的 3 条复核建议逐条处理。那份报告的分级是
**阻断 0 / 严重 0 / 建议 3**，四项重点（`is_element_gone` 矩阵、`same()` 失效、
`clickable_point` 形状、`quick.window` 身份）全部通过，5 项防退化回归无退化，
wheel 30 文件与 commit 逐字节一致。

- **修（契约冲突，建议-①）**：`Runtime.compare_elements` 原来把
  `NULL COM pointer access` 捕成 `return False`，与 `Element.same()`「失效抛
  `UiaStale`、不许回 `False`」的契约打架——provider 用 NULL 表达失效时，调用方会
  以为「元素换了」而去重定位错误的层。现在这一条按失效抛
  `UiaStale(op='compare_elements')`；Python 层传 `None` 仍回 `False`（那是真的
  「不是同一个」），其余错误照旧原样上抛由 `Element.same` 统一翻译。
- **修（防御缺口，建议-③）**：`quick.window()` 原来 `except Exception: return None`，
  权限不足（`0x80070005`）也会被吞成「没有这个窗口」，上层永远查不出为什么找不到。
  现在只对「找不到 / 元素已失效（`UiaStale` 一族、NULL 指针）」回 `None`，
  权限与参数错抛翻译后的 `UiaAccessDenied` / `UiaError`（`op='quick.window'`），
  与 `element_from_handle` / `focused_element` 的取舍完全一致。
- **文档（归因口径，建议-②）**：明确 HRESULT 分工——`0x80040201`
  `UIA_E_ELEMENTNOTAVAILABLE` → `UiaStale`；`0x80040202` `UIA_E_NOCLICKABLEPOINT`
  → `UiaError`。两者在 `clickable_point()` 上都回 `None`（判据
  `errors.is_no_clickable_point`），但在 `rect` / `name` 等属性路径上照抛，不吞。
  另把 `quick.window` 的「9.7 ms」标成**作者机空载口径**：复核机同条件
  `quick.window` 27.4 / 27.8 ms、`find_top_window` 46.9 / 48.3 ms（约 1.7×，
  差距来自后者多做 `identify()` 的 5 次属性读），绝对值随桌面窗口数与 provider 封送开销走。

门禁：`pytest tests` **1264 passed / 29 skipped / 323 subtests**（新增 12 条：
`compare_elements` 的 NULL→`UiaStale`、`None`→`False`、其余原样上抛、
`same()` 走通；`quick.window` 的找不到/NULL/`UiaStale`→`None` 与
权限/参数错照抛）、`pyflakes` 干净、`bench/api_tour.py` FAIL 0。

### 0.2.16（2026-12-26）

真 bug：**限深 `find_all` 只回 1 条**。`locator.find_all(parent, Level(depth=N))`
原来复用 `_bounded_search`，而那条路是给 `find_one` 写的——按 `foundIndex`
（默认 1）收够就早停。于是 `searchDepth=5` 的「找全部」也只交回第 1 个，
与「无限深那条路回全量」自相矛盾；调用方（如 FlowSo 的 `searchDepth=32`
语义对齐）拿到 1 条会误判成「窗口里只有一个」。

改法：`_bounded_search` 加 `collect_all` 参数，`find_all` 传 `True`（窗口内
**全部**命中，`foundIndex` 不参与早停）；`collect_all` 时 raw 视图那趟必跑
——控件视图只是 raw 的子集（非控件壳层下面的控件它看不见），不比对就是少收。
`find_one` / 验证链一律仍走 `collect_all=False`，语义零变化。

真机复验（静态 WinForms 靶窗 `spycore-action-target`，同一棵树，数字稳定）：
`searchDepth=1/2/3/4` → **5 / 9 / 10 / 10** 条，**34.8 / 41.6 / 41.8 / 42.8 ms**，
命中数随深度单调增长并在树底饱和（改前这四个深度全是 1 条）。资源监视器那类
每秒重画的窗口上数字会浮动（同一次会话里见过 923 / 1670 / 2128），只作量级参考。

门禁：`pytest tests` **1252 passed / 29 skipped / 323 subtests**（新增 3 条：
限深 `find_all` 收全量、深度窗口仍生效、`find_one` 未被带偏）、`pyflakes` 干净。

### 0.2.15（2026-12-26）

按第三方（WorkBuddy，对 0.2.13 轮子自建 venv + 自写 Win32 靶窗，明确未复用本院基线）的
3 条复核建议逐条处理，**1 条真 bug、1 条防御缺口、1 条文档过度归因**，另补 1 件 API：

- **文档**：0.2.13 把「跨进程口径慢 1.2~1.3×」整体归因为 COM 套间与进程漂移，在复核机器上
  **不可复现** —— 干净 venv 里两栈都是 `APTTYPE_MAINSTA(3)`（`CoGetApartmentType` 实测），
  8 组跨进程比值最大 **1.071×**，`focused` 跨进程反而更快（0.82 → 0.80）。README 改成条件性表述：
  那种抬升要「两栈套间类型不同 + 调用本身 1~6 ms」同时成立才会出现；本机当年的 1.32× / 1.23×
  保留为「本机记录」，不写成规律。
- **修（真 bug）**：`quick.element_from_handle` / `quick.focused_element` 的 docstring 写着「失效返回
  `None`」，实际对非法句柄（`-1` / `99999999` / `12345`）和**已关闭窗口的旧句柄**抛裸
  `_ctypes.COMError(0x80040201)`；`Element.same()` 对非 null 错误同样直抛裸 `COMError`。
  新增判据 `errors.is_element_gone`（收 `0x80040201` 元素不可用、`0x80070490` 句柄无效、
  `0x800706BA` / `0x80010108` 目标已退出，含 NULL 指针；**不收** `0x80070005` 权限与
  `0x80070057` 参数错 —— 那两种不是「没有」）：两个探针入口命中即回 `None`，其余
  `raise classify(...) from exc`；`same()` 改成 `raise self._translate(exc, 'compare_elements')`，
  失效元素报 `UiaStale` 而不是返回 `False`（返回 `False` 会被当成「元素换了」，处置完全不同）。
- **修（防御缺口）**：`clickable_point()` 对 `(POINT, ok)` 已正确检查 `ok`，但 comtypes 若返回
  **裸 `POINT`**（没有 `ok` 位）就分不清「真的是 (0,0)」与「失败摊成零值」，原来直接返回 `(0, 0)`，
  与「拿不到回 `None`、绝不编 `(0,0)`」打架。现在裸 `POINT(0,0)` 按拿不到处理；裸 `POINT` 非零值
  与 `(POINT, 1)` 照常返回。本机 15 个顶层窗口都返回元组，历史上从未触发。
- **新**：`quick.window(title) -> Element | None`，按顶层窗口名**精确**取活元素，一次
  `FindFirst(Children)`（本机 10.6 ms，找不到 53 ms）。此前只有 `find_top_window()` 返回 dict，
  想从窗口往下搜控件得自己拼 `root_element().find_first(...)`；也别为了拿窗口用 `top_level()`
  （枚举整个桌面 870 ms）。

验证：新增 `tests/test_probe_gone.py` 25 条把三条判据钉死（死了回 `None`、权限/参数错必须抛、
裸零值不许当有效点）；真机复验 `hwnd=99999999 / 12345 / -1` 与关窗后旧句柄全 `None`，
资源监视器 `same(自己) True`，`quick.window('资源监视器')` 10.6 ms 拿到元素并往下搜到「网络」页签。

### 0.2.14（2026-12-26）

按第三方（WorkBuddy，独立 venv + 自建 Win32 靶窗）对 0.2.12 的 6 条复核建议逐条处理，
**2 条真问题、4 条文档口径**，没有新增 API：

- **修**：`input.click(human=True)` 末尾重复一次 `move_to` —— 轨迹末步 `factor=1` 已精确落点，
  之前又无条件移动一次，每次拟人点击多 1 批 `SendInput`（18 批/19 事件 → **17 批/18 事件**）。
  `_move_human()` 现在返回「是否已精确落点」，`click()` 据此跳过重复移动。
- **修**：`actions.click` 在 `Invoke`/`LegacyIAccessible` 路径**静默丢弃** `human`/`hold` ——
  调用方拿到返回值以为点了拟人轨迹，实际一次鼠标没动。现在每 runtime 一条 `RuntimeWarning`，
  批量点击不刷屏；默认参数不报。
- **文档**：默认路径改为「一次移动 + 一次合批 `SendInput`（含 down/up），2 批 3 事件」；落点误差写明
  **每轴** ≤1 px（欧氏最大 1.414 px）；动作层归因表补测试机/起点/中位口径，并加入第三方第二组数字
  （`simulateMove` 43.9 / 473 / 302 ms 随起点变化）；`wait_change(interval>0)` 注明 Windows 定时精度
  使实际步长偏粗（设 1 ms 实测 ~1.9 ms）。

验证：`pytest tests` 全绿（+2 条告警单测、修正 2 条按旧口径写的步数断言）；真机复跑拟人点击
17 批/18 事件、直连 2 批/3 事件；`actions.click(btn, human=True)` 返回 `Invoke` 并给 1 条告警、第二次 0 条。

- `0.2.13`：补齐老包 API 面里的「探针类」入口（`Element.same()`、`Element.clickable_point()`、`quick.identify()`、`quick.element_from_point()`、`quick.element_from_cursor()`、`quick.element_from_handle()`、`quick.focused_element()`、`quick.peek_at_point()`、`quick.peek_at_cursor()`），并交付一件新的对标件 `bench/api_ab_sameproc.py`。
  用干净 venv 枚举老包 2.0.29 的 **295 个模块级符号 / 124 个 `Control` 方法 / 138 个 `WindowControl` 方法**，与 spycore 实际 `def` 名做差集，得到 **132 个候选 / 112 项名义缺口**（其中大量是本不必对齐的控制台、剪贴板、热键、HWND 工具）。本版只补**只读、语义中性**的一组——它们不改任何既有判级/匹配语义：`same()` 走 `CompareElements`（不比 RuntimeId）、`clickable_point()` 拿不到返回 `None`、`peek_at_*` 自带套间返纯数据、`element_from_*` / `focused_element` 返回活 `Element`（契约同 `root_element()`）。`top_level()` / `find_top_window()` 顺手改为复用 `identify()`，去掉一处重复拼装。
  性能口径是本版的结论：同进程交替口径下这批件持平偏优（**0.95× / 0.85× / 0.99× / 0.99×**），封装成本可忽略（`Element` 空包构造 0.0007 ms、`element_from_point` 比裸 COM 只多 0.08 ms）。本版曾把「跨进程口径慢 1.2~1.3×」整体归因为 COM 套间与进程漂移，**0.2.15 已更正为条件性表述**：那种抬升只在「两栈套间类型不同 + 调用本身 1~6 ms」同时成立时出现，第三方在干净 venv（两栈同为 `APTTYPE_MAINSTA`）实测 8 组跨进程比值最大 1.071×。README 因此新增「探针类 API 的同进程交替口径」一节，把两种口径的分工写在明面上：跨进程看趋势，同进程判有无短板。
    契约修正（干净 venv 冒烟抓到的）：窗口元素上 `GetClickablePoint` 会回 `UIA_E_ELEMENTNOTAVAILABLE`（`0x80040201`），原来被翻译成 `UiaStale` 抛出去，跟「拿不到返回 `None`」的文档打架。现在 `clickable_point()` 对 `0x80040201` / `0x80040202`（`UIA_E_NOCLICKABLEPOINT`）一律回 `None`，判据单独放在 `errors.is_no_clickable_point`；**同一条 HRESULT 在 `rect` / `name` 这些属性读路径上仍是 `UiaStale`**，不许被这条判据带偏（单测两边都钉住）。\n一处架构收敛：点解析原语 `ElementFromPoint` 原只许住在老链漏斗 `live_access` 与新链 `uiapi/session`，被 `tests/test_atomic_policy.py` 的 `FunnelGuard` 扫源码守着。本版没有放宽这条守卫，而是把原语收敛成 `session.element_at_point(rt, x, y)` 一份实现，`Session.at_point`、`Session.tree_at_point`、`quick.element_from_point` 三处共用（原先后两处各抄一份 `try/except + Element()`），`quick` 这层只剩「屏内判定 + 转调」。
  门禁：`pytest tests` 1222 passed / 29 skipped / 323 subtests（含 `test_atomic_policy.py` 36 条架构守卫全绿）、`pyflakes spycore` 干净、`bench/api_tour.py` FAIL 0；`tests/test_uiapp_core.py` 新增 15 条单测，专门钉边界（`same(None)` 不碰 COM、provider 说「没点」时不许退化成 `(0, 0)`、`element_from_handle(0)` 不发起 COM 调用、屏外点不问 provider、`peek_at_point` 上游抛错返回 `None`、`quick` 确实转调会话里的唯一原语、`0x80040201` 在 `clickable_point` 上回 `None` 但在 `rect` 上仍抛 `UiaStale`）。
- `0.2.12`：三条硬账。① **双屏点击坐标（阻断级，历史遗留）**：`input.move_to` 只发 `MOUSEEVENTF_ABSOLUTE` 未带 `MOUSEEVENTF_VIRTUALDESK`，Windows 按主屏宽度折算，双屏 3840×1080 下 `x=883` 实际落到 `441`、副屏完全点不到——第三方独立靶窗实测暴露，0.2.11 及以前一直存在。修后主屏三点 + 副屏两点落点误差 ≤1 px，副屏窗口 `click_center` / `actions.click` 各 3/3 命中。② **`wait` 超时诊断兑现承诺**：`UiaTimeout` 消息现在带「实际等 0.120s（预算 0.1s）/ 轮询 5 次未成立」，并把 `elapsed` / `polls` 挂到异常上；`interval=0` 紧凑轮询在轮空 50 次后自动退到 1 ms、200 次后退到 10 ms，不再长时间空转。③ **动作参数可调**：`input.click(..., hold=0.0)` 控制按下→抬起间隔（老包写死 0.05 s，`waitTime=0` 也去不掉，这正是同语义下它每次点击多 50 ms 的原因）；`input.set_human_like()` / `human_like()` 上下文 / 单次 `human=True` 提供拟人轨迹（16 步 / 0.10 s / 缓入缓出，默认关），`actions.click(element, human=..., hold=...)` 一并暴露。README 把「鼠标点击差异」从单一 `simulateMove` 归因改成分量拆分表（尾睡 500 ms + 按住 50 ms + 平滑移动 110~411 ms），并新增「多屏 VIRTUALDESK」「拟人轨迹是可关的开关」两节。
- `0.2.11`：补上「动作层」这块一直没量的账，并把等待原语补齐。实测（`bench/action_latency.py` + `bench/action_target.ps1` WinForms 靶窗，3 轮 × 20 次取中位）——`uiautomation` 每个动作末尾硬睡 `OPERATION_WAIT_TIME = 0.5 s`，所以它**开箱**每次 Invoke/Toggle/SetValue 都是 503 ms 级；拿掉睡眠（`waitTime=0`）后两栈基本持平（Invoke 调用 0.72×、SetValue 0.85×、Toggle 后立刻读 0.89×、Toggle 1.09× 在噪声区），差别只在鼠标点击：老包 `Control.Click` 默认平滑移动光标 110 ms 起步，本层 2.7 ms。配套新增 `wait.wait_change(read, base)` / `wait.wait_value(element, expected)`：动作前取基线、动作后等它变，返回实际等待秒数、超时抛 `UiaTimeout`（消息带耗时与轮询次数），默认 `interval=0` 紧凑轮询——「点一下并确认生效」2.5 ms 级而不是 500 ms 级。README 新增「动作层：点一下到看见结果」一节（含两种口径的表与复跑命令），`bench/` 随包新增 `action_target.ps1` 与 `action_latency.py`，别人可以自己复跑。
- `0.2.10`：第三方独立复核（WorkBuddy，对 0.2.9 轮子另建干净 venv、自写脚本）分级 **阻断 0 / 严重 0 / 建议 3**，三条全改：
  ① **结果消费段纳入保护**：`find_all` 原来在重试循环之外读 `found.Length` / `GetElement(i)`，一个「truthy 但坏掉」的数组会让裸 `ValueError('NULL COM pointer access')` 漏给调用方、只问 1 次。现在整段都在 `try` 里，NULL 一律算一次尝试（与「回 NULL 数组」「调用时抛 NULL」同口径），第 3 次仍 NULL 才抛 `UiaError`。
  ② **失败路径诊断收紧**：三次 NULL 的 `UiaError` 以前 `__cause__` 是 `None`，现在带上最后一次原始异常，便于分辨 provider 是「不给结果」还是「报错」；异常形态的文案从「只回 NULL」改成「只**抛** NULL COM pointer access」；NULL 判据从宽泛子串 `'NULL COM pointer' in str(exc)` 收紧为 comtypes 那条固定消息前缀匹配——`'upstream said: NULL COM pointer is deprecated'` 这类无关文案不再白重试三趟（实测 1 次就转 `UiaError` 且保留 cause）。
  ③ **文档补不对称说明**：`find_first` 保持一发式、NULL → `None`（FindFirst 未命中本来就回 NULL，重试会让所有正常否定查找多问两趟），README 新增「`find_first` 的 `None` 有两种来源」一节，把这个边界写在明面上，不留给使用者猜。
  另外补上 `spycore.__version__`（`importlib.metadata` 读取，源码树 fallback `0.0.0+source`），并把 `__init__` 里「GlobalControlSpy 的 COM 边界层」那段旧自我介绍改成 UI Automation 层的说法——对外包不该这么自我介绍。
  复核同时确认 0.2.9 两条改动成立：`cached=True/False` 两路在 NULL 两种形态下均 3 次尝试、退避 `[0.02, 0.04]`、全 NULL 抛 `UiaError`；真未命中只问 1 次返回 `[]`；8 线程 all-NULL 整体 63 ms（退避是并行睡眠、非全局串行）；0.2.7 轮 A/B/C/D/S 用例无回退；wheel 25 个 `.py` 对 tag `9785769` blob SHA 25/25 一致。

- `0.2.9`：第三方独立复核（WorkBuddy，对 0.2.8 轮子另建干净 venv、自写脚本）分级 **阻断 0 / 严重 0 / 建议 3**，三条全改：
  ① `find_all` 的 **NULL 第二种形态**也纳入重试——除了「回一个值为 NULL 的数组指针」，comtypes 还会在访问时抛 `ValueError: NULL COM pointer access`，0.2.8 里这条分支仍 `return []`，等于把同一类假绿留在原地。现在两种形态都算一次 NULL 尝试（20/40 ms 退避），第 3 次仍是 NULL 才抛 `UiaError`；「真的没命中」provider 回的是**有效空数组**（`Length=0`，只问一次、不重试不睡，返回 `[]`）。真机复验：资源监视器 `find_all(Descendants, name='绝不存在的名字')` → `[]`；`find_all(Descendants)` → 5,398 条，两条路都没被这条改动拖慢。
  ② 打包疏漏：0.2.8 的 README 声称新增 `bench/live_cache_check.py`，但它**不在 tag v0.2.8 / main 树**里（`_sync_from_source.ps1` 只同步了 `bench_ab.py`、`api_ab.py`）。本版把 `bench/live_cache_check.py`、`bench/api_tour.py` 补进同步清单，仓库内 `bench/` 与源码树一致。
  ③ 文档口径：按 ② 的实测更正 0.2.7 旧行为描述（旧版是**抛裸** `ValueError`，不是回 `[]`），并把 `find_all` docstring 更新到「两种 NULL 形态 + 三次尝试 + 有效空数组只问一次」。
  配套改法：旧用例 `test_find_all_null_becomes_empty`（它固化的正是「NULL 当空」）改写为 `test_find_all_null_is_not_empty`（NULL 三次 → `UiaError`），新增「NULL 以 ValueError 形态出现 → 重试 2 次后拿到结果」「三次都 ValueError → `UiaError`」「有效空数组 → 只问 1 次、返回 `[]`」三条。
  复核同时验证 0.2.8 两条改动本身成立：注入真实 NULL 指针 `k=1/2/3` 的分支行为与退避序列 `[0.02]`/`[0.02, 0.04]`、真未命中只调 1 次、常态命中代理计数 1 次、`com_apartment()` 全程 `root_element() is r1` 且 `CoInitialize 7 == CoUninitialize 7`、4 线程并发 4/4。性能侧照旧：状态读 0.36×/0.47×/0.40×、整树 ms/节点 0.577×、单属性实时读 0.91×~1.06× 贴地板、`text()` 0.412×，wheel 内 25 个 `.py` 对 tag `e777bc8` 的 blob SHA 25/25 一致。

- `0.2.8`：`find_all` 把「provider 回了 NULL 元素数组」和「真的没命中」分开——资源监视器 `FindAll(Descendants, true_condition)` **首次会回一个 ptr=0 的数组指针**，紧接着同一条件再调一次能回 10556 个元素；0.2.7 及以前这条路上有两处都不对：provider **回 NULL 数组指针**时被当成空列表（假绿）；provider **抛** `ValueError: NULL COM pointer access` 时同样被吞成空列表。现在：NULL 数组带 20/40 ms 短退避**重试到第 3 次**（资源监视器实测会连 NULL 两次），仍是 NULL 才抛 `UiaError`（消息写明是 NULL 不是空结果）。配套新增 `bench/live_cache_check.py`：真机逐条验「活值不会被缓存」（展开状态改后仍读新值 / `SetValue` 后 `text()` 读新值 / `clear_patterns()` 后仍可读 / 不支持的 Pattern 连两次都给 None），末行 `ALL PASS` 才算过；脚本自身也修了两处坑（`ExpandCollapseState=3` 是 LeafNode 不能 `Collapse`、还原状态的分支写反）。
  另外修掉第三方独立复核（WorkBuddy，2026-12-26，对 0.2.7 轮子另建干净 venv 全独立跑）提的唯一一条建议：`com_apartment()` 嵌套时**内层退出就** `drop_thread_runtime()`，于是 `with com_apartment(): root_element(); find_top_window(...); root_element()` 两次根不是同一个对象，根缓存被打断。改成按线程计数、只在最外层退出时 drop。该报告对 0.2.7 的分级是 阻断 0 / 严重 0 / 建议 1（缓存不缓存死活值、不误杀 Pattern、根不串线程、状态读约 0.39×、整树 ms/节点 0.56×、单属性实时读 1.01×~1.12× 贴地板）。
  门禁 1169 passed / 29 skipped / 323 subtests，公开 API 巡游 FAIL 0，`bench/live_cache_check.py` ALL PASS。
- `0.2.7`：按「常用 API 逐个对表」(`bench/api_ab.py`，17 个场景，两栈独立进程 × 3 轮中位) 逐项优化，赢的地方全部落在「少跑一趟 COM」：① `quick.root_element()` 按 Runtime 缓存桌面根，0.066 ms → **0.0003 ms**；② `Element.pattern()` 缓存 `(PatternId, typed, interface)` → Pattern 对象，并且**「不支持」也缓存**（记事本 Edit 对 TextPattern 每次必败，不该每次都去撞），`GetCurrentPattern` 0.137 ms → **0.0004 ms**；存量用法若遇到控件换能力，调新增的 `Element.clear_patterns()` 作废。③ 由此「状态读」从 2 趟往返降为 1 趟：展开状态 0.251→0.097 ms、滚动位置 0.413→0.208 ms、勾选状态 0.630→0.262 ms（老包对应值）；`text()` 0.342→0.264 ms。④ README 补 17 行逐 API 对表与「我们赢在哪、哪里注定追不上（单属性实时读是 provider 地板）」的结论。门禁 1165 passed / 29 skipped / 323 subtests，公开 API 巡游 FAIL 0。
- `0.2.6`：仓库收进 `bench/api_tour.py`（公开 API 巡游，93 个符号真机跑一遍，当前 FAIL 0），改完代码先跑它再发版；README 补该脚本用法。
- `0.2.5`：`pattern()` 把「值为 NULL 的指针对象」也当成「不支持该模式」（记事本 `Edit` 对 TextPattern 就是回 NULL 指针，原先漏出去后 `text()` 抛 `AttributeError: POINTER(IUnknown) has no attribute DocumentRange`）；`text()` 的 Value 分支改用 comtypes 真正的 getter `CurrentValue`（原先读 `pattern.Value` 100% 抛 `UiaError [text] value`）；`actions` 公开 `INVOKE/CLICK/EXPAND/SET_VALUE` 等现成动作常量与 `action()` 工厂，外部用户不再需要自己造动作类；README 补「模块一览」。
- `0.2.4`：`find_all`/`find_first` 在 provider 拒绝缓存请求（`E_FAIL 0x80004005` / `E_INVALIDARG 0x80070057`）时**降级为实时查询**而不是抛 `UiaError`，元素 `is_cached=False`，并给一条「provider 拒绝了缓存请求」的 `RuntimeWarning`（每 runtime 一次）。实测资源监视器 `find_all(Descendants, cached=True)`：修前抛错，修后 5800 节点正常返回、只提醒一次。
- `0.2.3`：`Element` 加**线程护栏**——创建时记线程，跨线程使用首次给 `RuntimeWarning`（每个 runtime 一次），设 `SPYCORE_STRICT_THREAD=1` 改抛 `UiaWrongThread`（新增异常，已进 `spycore.uiapp.__all__`）；护栏立在 `raw`/`_read_live`/`prime_subtree`/`_condition`/`pattern`/`children`/`raw_children`/`document_text`/`text` 九个入口。真机同线程读 0.118 ms/次，护栏不在热路上。
- `0.2.2`：关窗/杀进程后的 `E_ACCESSDENIED` 不再一律报 `UiaAccessDenied`——出错路径补一次反向探测（读同一元素的 ProcessId），读不到就判 **`UiaStale`**；真 UIPI 拦截仍是 `UiaAccessDenied`。`name`/`rect`/`children()`/`find_first` 四条路径均真机实测覆盖，单属性读 A/B 仍为老包 1.05×。
- `0.2.1`：`Element.pattern()` 默认把 `GetCurrentPattern` 交回的裸 `POINTER(IUnknown)` **QI 到强类型接口**（`IUIAutomationWindowPattern` 等，`typed=False` 可关）——0.1.0 的成品动作全栽在 `AttributeError` 上就是这一步；`Requires-Dist` 补 `psutil>=5.9`（`session.tree(crash_watch>0)` 依赖它）；`Runtime.bind()` 首次绑定加锁；新增 `quick.warmup()`；`bench` 属性标签按权威 `PropertyId` 逐条订正。
- `0.2.0`：修 `Window/ScrollItem` PatternId 对调（10009/10017）、新增文本与成品动作/等待/窗口工具、删占位 URL。
