# spycore

[![license](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE) [![python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml) [![status](https://img.shields.io/badge/status-beta-orange.svg)](#compatibility--deprecation-policy)

**A fast, low-overhead Windows UI Automation (UIA) layer for Python.** It talks straight to `IUIAutomation` through `comtypes` — no `uiautomation`, no `pywinauto`, no Win32 wrapper baggage. Built for tools that need the *whole* control tree quickly: desktop RPA, control inspectors, accessibility probes, test harnesses.

Language: **English** (this file) · [中文](README.zh-CN.md) — the Chinese README is the exhaustive reference (every module, every measurement trap, the full changelog).

- Whole-subtree cached build in one call (`prime_subtree`), then per-level expansion is a local `GetCachedChildren`
- Owns its COM apartment and worker model; property reads, actions and verification each get the right thread
- Caches only the 7 properties a tree actually needs — a leaner cache request means a cheaper provider round trip
- One error family (`UiaError` / `UiaStale` / `UiaNotFound` / `UiaPatternUnsupported`), so "unreadable" never silently looks like "empty"
- Same-scope benchmark vs `uiautomation 2.0.29`: **tree build 1.7×–5.3× faster** (Notepad 1.7×, Excel 4.6×, Task Manager 5.3×, Resource Monitor 3.2×); single-node micro-ops trade blows in `0.89×–1.60×` — that part is UIA's own control-view provider, and it is stated, not hidden

> Status: `1.1.0`, public surface frozen (29 modules / 241 public names). First consumer: the desktop control-inspection tool GlobalControlSpy.
> Keywords: UI Automation, UIAutomation, IUIAutomation, Windows automation, COM, comtypes, accessibility, control tree, RPA, desktop testing, AutomationId, ControlType, cached subtree.

## Install

**Not on PyPI yet** — install the wheel from a GitHub Release:

```powershell
# straight from the release asset
pip install https://github.com/MeSeanLi/spycore/releases/download/v1.1.0/spycore-1.1.0-py3-none-any.whl

# or download it first and install offline
pip install spycore-1.1.0-py3-none-any.whl
```

From source (this repository is also the release tree; only the `spycore` package is installed): `pip install .`

Requirements: Windows 10/11, Python ≥ 3.10, `comtypes ≥ 1.4`, `psutil ≥ 5.9`. Since 0.2.32 the UIA type library ships inside the wheel, so first use no longer generates it on the fly. Note: Python 3.14 venvs do not bundle `setuptools`; use another interpreter to build from source.

## Migrating from `uiautomation`

A symbol-by-symbol map for the most-used APIs is in [`MIGRATION.md`](MIGRATION.md); every symbol in that document is checked by a test, so a typo turns the gate red. One-line comparison:

| old package | spycore |
|---|---|
| `auto.WindowControl(Name='x')` | `quick.window('x')` |
| `ctrl.Click()` / `ctrl.SetValue('x')` | `actions.click(ctrl)` / `actions.set_value(ctrl, 'x')` |
| `win.Control(Name='x', searchDepth=1)` | `win.find_first(name='x', depth=1)` |

## 30-second quick start

```python
from spycore.uiapp.quick import com_apartment, root_element, find_top_window
from spycore.uiapi.walk import build_tree

with com_apartment():                                # create the COM apartment; restored on exit
    hit = find_top_window("Resource Monitor")        # one FindFirst, ~6 ms
    win = root_element().find_first(scope=2, name="Resource Monitor")

    node, truncated = build_tree(win, cached=True)   # the whole subtree in one shot
    print(len(list(node.iter_descendants())), truncated)
```

Prefer data over objects when crossing threads: `quick.peek_at_cursor()` returns a plain dict and never raises.

## Runnable examples (`examples/`)

Ten examples, **each one actually runs**; a missing environment prints `SKIP` and exits 0 (not a failure). The `tests/test_examples_run.py` gate runs all of them on every build — examples rot faster than code, so an unrun example is a lie.

```powershell
python examples\01_hello_uia.py
```

| File | What it teaches | Needs |
|---|---|---|
| `01_hello_uia.py` | minimal self-check: `warmup()` + read the desktop root | — |
| `02_top_windows.py` | list top-level windows in ~40 ms (pure data) | — |
| `03_find_window.py` | get a window as an **element**, read rect / children / clickable center | — |
| `04_walk_tree.py` | `build_tree` snapshot → pure data tree, thread-safe | — |
| `05_actions.py` | action layer: pattern first, coordinate fallback second | `bench\action_target.ps1` |
| `06_wait.py` | wait primitives; `wait_until` returns a verdict, `wait_change/wait_value` return seconds | — |
| `07_events.py` | events: pay the first-registration cost with `prewarm()`, then `listen_nowait` | — |
| `08_capture_template.py` | screenshot + template match, self-validated by finding itself (score must be 1.0) | — |
| `09_point_probe.py` | screen point → element; also prints per-monitor DPI and the virtual screen | — |
| `10_diag.py` | degradation is visible: which fast path was not taken in this run | — |
| `demo.py` (`pkg/examples/`) | the old demo: find a window, build the tree, print descendants | a matching window title |

## API at a glance

| Task | Call |
|---|---|
| Create / restore a COM apartment | `quick.com_apartment()` |
| Warm up before concurrency (strongly recommended) | `quick.warmup()` |
| Typed pattern access | `el.pattern(10009)` → `IUIAutomationWindowPattern`; `typed=False` for the raw interface |
| Desktop root / top-level windows | `quick.root_element()`, `quick.root_children()`, `quick.find_top_window(title)`, `quick.top_level()` |
| Find by name / property | `el.find_all(scope=..., cached=..., name=..., automation_id=..., control_type=...)`, `el.find_first(...)` |
| Direct children | `el.children()` (control view), `el.raw_children()` (raw view) |
| Build a whole tree | `uiapi.walk.build_tree(el, max_depth=, max_nodes=, should_descend=, on_node=, cached=True)` |
| Read properties | `el.name / rect / automation_id / class_name / control_type / is_enabled / is_offscreen / runtime_id`, or `props.live_value(raw, pid)` |
| Are two elements the same? | `el.same(other)` — uses `CompareElements`, raises `UiaStale` if either side is gone (`same(dead, dead)` raises, it does not return `True`) |
| The one clickable point | `el.clickable_point()` → `(x, y)`, or `None` when the provider reports no clickable point (**never** `(0, 0)`) |
| Element from point / handle / focus | `quick.element_from_point(x, y)`, `quick.element_from_handle(hwnd)`, `quick.element_from_cursor()`, `quick.focused_element()` — return `None` if gone, raise on access-denied / bad-arg |
| Window element by title | `quick.window('Notepad')` — Win32 handle fast path first (1.3–1.8 ms), `FindFirst` fallback (10–27 ms); `None` if gone |
| Window data only | `quick.find_top_window(title)` → dict; `as_element=True` for a live element |
| Data only, any thread | `quick.peek_at_point(x, y)`, `quick.peek_at_cursor()`, `quick.identify(el)` |
| Read text | `el.text()` (Text → Value → Name), `el.document_text()` (Text only, raises `UiaPatternUnsupported` if absent) |
| Generic actions | `actions.apply(el, action)` with `actions.INVOKE / CLICK / DOUBLE_CLICK / RIGHT_CLICK / SET_FOCUS / EXISTS / EXPAND / COLLAPSE / TOGGLE / SELECT / SET_VALUE`, or build your own via `actions.action(...)`; `can_apply(el, action)` asks without acting |
| Ready-made actions | `actions.select / toggle / expand / collapse / set_value(el, 'x') / get_value / close_window`, plus `is_selected / toggle_state / expand_state` |
| Actions with verification (1.1.0) | `actions.click(el, verify='none'|'alive'|'identity')` |
| Identity-only bulk reads (1.1.0) | `win.find_all(cached=True, fields=props.IDENTITY_FIELD_KEYS)` |
| Win32 cross-check (1.1.0) | `quick.rect_cross_check(el)`, `quick.win32_rect(hwnd)`, `quick.win32_class_name`, `quick.win32_process_id` |
| Waiting | `wait.wait_until(pred, timeout=5)`, `wait_exists(el)`, `wait_gone(el)`; raises `UiaTimeout` |
| Window control | `window.foreground / show / minimize / maximize / rect / title / close` (element or hwnd) |
| Long work off-thread | `worker.UiaWorker`, `com_runtime.ComWorker`, `live_access.live_worker()` |

Modules under `spycore.uiapp` are stateless functions or `Element` methods — there is no inheritance hierarchy to learn.

## Performance

Same machine, two independent processes, interleaved rounds, median. Target: Resource Monitor (~5,500 nodes).

| Item | spycore | uiautomation 2.0.29 | ratio |
|---|---|---|---|
| Whole tree + per-node properties | **7.33 s / 5,491 nodes** | 20.93 s / 5,425 nodes | **0.35× (2.9× faster)** |
| Cold start → desktop root | 55.3 ms | 56.2 ms | 0.98× |
| Top window by name | 6.56 ms | 5.70 ms | 1.15× |
| New window + first child enumeration | 10.25 ms | 10.16 ms | 1.01× |
| Repeat child enumeration, same element | 3.95 ms | 3.30 ms | 1.20× |
| Single live property read | 0.154 ms | 0.136 ms | 1.14× |

The release gate uses **same-process ratio** instead of absolute numbers, because this machine is never idle: `bench/api_ab_sameproc.py`, 15 rounds × 40 iterations, alternating the two stacks inside one process. Ten fixed items, two load levels (background ~58% busy, loaded 100%). Result: **2 items ahead** (`focused` 0.84×, `children16` 0.74–0.78×), **8 flat** (0.96–1.04×, inside round-to-round drift), **0 behind**.

### Action layer

UIA actions are asynchronous: `Invoke()` returns before the UI changes. So "how long did a click take" needs two numbers — the call itself, and call → visible result.

| Scenario (call + wait until visible) | spycore | old package, `waitTime=0` | new/old | old package, out of the box |
|---|---|---|---|---|
| `Invoke` call itself (back to back) | **0.79 ms** | 1.09 ms | **0.72×** | 503 ms |
| `Invoke` → counter +1 | **2.46 ms** | 2.87 ms | **0.86×** | 503.5 ms |
| `SetValue` → read back the same | **2.98 ms** | 3.51 ms | **0.85×** | 503.4 ms |
| Real mouse click → counter +1 | **2.69 ms** | 115 ms | **0.02×** | 616 ms |

The old package's out-of-the-box 500 ms is not COM latency — it is `time.sleep(waitTime)` with `waitTime=0.5` at the end of every action. With that sleep removed the two stacks are close (0.72×–1.09×); where spycore wins, it wins by skipping one COM round trip. The mouse-click gap decomposes into three parts that are reported separately rather than hidden behind a single `simulateMove` claim: the 500 ms tail sleep, a hard-coded 50 ms hold inside `Click()`, and the smooth cursor movement (43.9 ms at a nearby start, up to 473 ms at 783 px).

Instead of guessing a fixed delay after an action, wait for a cheap fact:

```python
from spycore.uiapp import actions, wait

base = label.name                                    # baseline before acting
actions.apply(button, actions.INVOKE)
wait.wait_change(lambda: label.name, base)           # returns how long it actually waited, ~0.5 ms

actions.set_value(edit, 'abc')
wait.wait_value(edit, 'abc')
```

## Action verification tiers (1.1.0)

| Tier | What is checked | Cost (element from a cached tree) | Use for |
|---|---|---|---|
| `'none'` (default) | nothing; send as soon as the pattern is obtained | baseline 0.697 ms | batch scripts, UI known to be static |
| `'alive'` | window handle still alive before acting (`IsWindow`) | **+0.013 ms** | guarding "the window is already gone" |
| `'identity'` | pre-action identity fingerprint (RuntimeId taken free from the cached tree), re-read and compared after acting | **+0.079 ms (+11%)** | human-speed interaction where "did I hit the same control" matters |

`'alive'` only proves the window exists — **a rebuilt control passes it**. `'identity'` raises `UiaStale` in exactly that case, so the caller can relocate. On a live element (`cached=False`) `identity` costs **+0.669 ms (+92%)**; that worst case is documented, not buried. When RuntimeId is unavailable (some providers return an empty sequence) the call records `diag` reason `action.verify_no_id` and degrades to the alive check — it does not pretend to have verified. An invalid tier raises `ActionUnsupported` instead of silently behaving like `'none'`.

Measured with `bench/verify_tiers.py`: 300 iterations per tier, tier order shuffled every round, paired differences within a round. A first version that cycled in fixed order measured a fake `alive +0.232 ms`; shuffling made it disappear — ordering bias is not tier cost.

## Field-selective caching (1.1.0)

`props.IDENTITY_FIELD_KEYS` is the five identity fields (`runtime_id, name, class_name, control_type, rect`). `fields=None` (the default) reuses the exact same cache-request objects as 1.0.0, so behavior is byte-for-byte unchanged; pass a field set and the request is built from it, with one shared instance per field set.

```python
from spycore.uiapp.props import IDENTITY_FIELD_KEYS
rows = win.find_all(cached=True, fields=IDENTITY_FIELD_KEYS)   # identity fields only
```

This saves one provider round trip per node per omitted property — the wider the hit set, the more it saves. An unknown property name raises `ValueError` naming it; an empty set raises `ValueError`; a bare string raises `TypeError` (`fields='name'` is a mistake, not "one field"). `fields` only matters for `cached=True`.

## Win32 cross-check (1.1.0)

`rect_cross_check(element)` compares the UIA rectangle against `GetWindowRect`. UIA stays authoritative: a mismatch records `diag` reason `win32.rect_mismatch` and still returns the UIA value; an unreadable handle records `win32.hwnd_unreadable`. This is evidence collection for "two sources disagree", not a replacement source.

## Events

One dedicated STA thread plus a message pump turns UIA callbacks into queues:

```python
from spycore.uiapp import events, quick

with quick.com_apartment():
    bus = events.EventBus()
    sub = bus.listen('focus', None, maxsize=32)     # focus events are desktop-scoped: target=None
    got = events.wait_for('focus', None, timeout=2)
    sub.close(); bus.close()
```

Measured costs: `AddFocusChangedEventHandler` registration **360–390 ms**, unsubscribe 6 ms, window-scoped invoke/structure/property registration 1.5–3.3 ms, focus delivery latency 12–14 ms. Ten consecutive focus changes arrive as **one** event (UIA coalesces).

Three hard rules:

1. Focus events are global — `target` must be `None`; filter by hwnd yourself if needed.
2. Events are coalesced, so "how many arrived" is not "how many happened"; judge on state.
3. WinForms/Win32 hybrid controls behind the MSAA bridge report **only** focus events. To know "the button was clicked", use state or pixels, not events. In the 1.1.0 measurement, child-added / child-removed / property-changed produced **0/0/0** events on that target, while re-enumerating the affected branch costs 9.07–12.86 ms — which is why the shipped recipes (`bench/event_recipes.py`) always carry an enumeration fallback.

## Template matching

Pure Python, zero dependencies (no Pillow / OpenCV / numpy):

```python
from spycore.uiapp import capture

shot = capture.grab_window(hwnd)
tpl = capture.Template.from_shot(shot, rect)
for hit in capture.find_image(tpl, shot=shot, tolerance=8, min_score=0.9):
    print(hit.left, hit.top, hit.score, hit.center)
```

Measured with a 160×32 template on a 3840×1080 dual-screen machine: 420×220 region at `step=1` **16 ms** (score 1.0000, ≤1 px error); full screen at `step=1` **1.05 s**, at `step=4` 69 ms (integer-aligned positions only, one pixel off misses the block). Prefer passing `region`; use `step>1` only as a coarse "is it there" probe.

## Threading and COM

- Call `quick.warmup()` once before concurrent collection. Four threads cold-starting at the same time failed 3 of 4 in measurement with a bare `COMError(-2147467259)`; the first bind is serialized internally, but pay that cost outside your timing window.
- One runtime per thread (`com_apartment()` creates and tears it down).
- Cross threads, pass **data** (`LiveHit` / `TargetSeed` / dict), never an `Element`. `Element` carries a thread guard that warns once per runtime; set `SPYCORE_STRICT_THREAD=1` to turn that into `UiaWrongThread`.
- The guard is about objects crossing threads, not about apartment type: `Runtime.bind()` in an MTA thread is legal. Rules in one sentence: **objects follow threads, apartments are your choice.**

## Error model

`classify(exc, op=...)` turns comtypes `COMError` into the `UiaError` family. `UiaStale` means the element is gone (retrying is pointless); `UiaPatternUnsupported` means the control does not support that pattern (not a failure).

Destroyed-window semantics matter here: providers do **not** raise for a control whose window was destroyed while the process lives — they return defaults (`name` = `''`, `rect` = all zeros, `is_enabled` = True). spycore probes `IsWindow(NativeWindowHandle)` **unconditionally** before every property and rect read, and raises `UiaStale` when the handle is gone. The handle read is cached per element, so steady-state cost is one local `IsWindow` (~0.1 µs). Denied access is distinguished from a dead element by a reverse probe, so `UiaStale`-based relocation behaves as expected.

## Out of scope

`uiautomation 2.0.29` is a 484 KB single file that also ships a Win32 toolbox. spycore deliberately does not re-implement those; each has a library that has done it longer.

| Not included | Use instead |
|---|---|
| Screenshots / GDI+ bitmaps (beyond the built-in matcher) | `mss`, `Pillow.ImageGrab` |
| Clipboard | `pyperclip`, `win32clipboard` |
| Process enumeration / kill / elevation | `psutil`, `subprocess`, `ShellExecute` |
| Global hotkeys | `keyboard`, `pynput` |
| Raw input injection | `pynput`, `pyautogui` (this package keeps clicks and key presses only) |
| MSAA / `Accessible*` bridges | `QueryInterface` to `IAccessible` when you need it |
| Friendly wrappers for all 22 patterns | `el.pattern(pid)` gives the raw interface; ids in `patterns.ALL_PATTERN_IDS` |

Reason: package size and extra binary dependencies are the direct cause of "nobody can install it"; re-implementing all of that would mean writing the old package again.

## Compatibility & deprecation policy

**The public surface is written down, not guessed.** Every module declares an explicit `__all__`; a full-package scan yields **29 modules (26 public) + 3 declared-internal, 241 public names**, snapshotted in `pkg/api_surface.txt` (human-readable `pkg/API.md`, both auto-generated). Two import styles are both permanently supported: `from spycore.uiapp.actions import apply` and `from spycore.uiapp import actions`.

Version semantics (promised since 1.0):

| Change | Version slot |
|---|---|
| Bug fix, internal change, new optional parameter (defaults unchanged) | PATCH |
| New public name or module | MINOR |
| Remove / rename public name, change a default, change semantics | MAJOR (not within 1.x) |

Deprecations follow a three-step process: docstring note plus `DeprecationWarning`, keep for at least two minor versions, then remove and record it in the changelog.

## License

Apache License 2.0 — see [`LICENSE`](LICENSE). Copyright 2026 MeSeanLi.

Commercial use, modification and closed-source redistribution are allowed; keep the license and copyright notice and mark modified files. The license grants patent rights (section 3) and does not grant trademark rights (section 6) — please do not name your product `spycore`.

## Changelog

Full history with measurements and acceptance evidence lives in the [Chinese README](README.zh-CN.md#changelog). Recent releases:

- **1.1.0** — optional action verification tiers (`verify=`), field-selective cache requests (`fields=`), Win32 rect cross-check, event-increment recipes. Public surface 235 → 241 names, add-only.
- **1.0.0** — public surface frozen (29 modules / 235 names) after three rounds of independent acceptance by a separate agent in a clean venv; 1.x is add-only.
- **0.8.x** — destroyed-window semantics hardened, stale-vs-denied split, `same(dead, dead)` raises.
- **0.5.0** — startup latency (import 95.7 ms vs 113.5 ms, 0.84×).
- **0.4.0** — same-process A/B gate across two load levels: 2 ahead, 8 flat, 0 behind.
