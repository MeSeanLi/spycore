# -*- coding: utf-8 -*-
"""建 0.2.24 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\Python314\\python.exe D:\\spycore\\_release_0224.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.24'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.24-py3-none-any.whl'

BODY = """## 0.2.24 — 把第五份独立复核的 5 条建议全部落地

来源：第三方独立复核（针对 0.2.22，自建干净 venv + 自写 Win32 靶窗，**阻断 0 / 严重 0 / 建议 5**）。
这一版五条全做，其中两条改了对外行为。

### 1. `wait.window` 默认 `interval` 0.05 → 0.2，并把 `timeout` 语义写清

复核实测：预算 1.2 s、实际 1.598 s / 轮询 2 次。根因不是轮询太密，而是**单次
`FindFirst(Descendants)` 本身要 1.2~1.6 s**（桌面窗口多时等于全桌面枚举）。默认间隔改 0.2：
窗口真会弹时第一次就命中、代价不变；不会弹时少白跑几十次全桌面枚举。

docstring 里补了一条以前没写的大实话：**`timeout` 只控制「要不要再探一次」，不中断已经
发出去的查找**。预算 0.8 s 实测等出 6.0 s 是正常的，那 6 s 花在单次 COM 调用内部。要硬截止
只能在外面套线程，本层不假装能做到。

### 2. 窗口入口统一：`find_top_window` 补 `hwnd` + `as_element`

```python
data = quick.find_top_window('资源监视器')                     # 多一个 hwnd 键
el   = quick.find_top_window('资源监视器', as_element=True)     # 与 quick.window 同一个元素
```

- `hwnd` 新增键：拿到窗口常要按句柄截图 / 置前 / 传给别人，没它就得再找一遍（多一次 UIA 往返）。
- `as_element=True` 与 `quick.window` 走同一条实现，两个入口不再分叉 —— **要数据用默认，
  要活元素用 `as_element`**。它必须在调用方线程的 COM 上下文里调：本函数刻意不自建临时套间，
  否则返回的元素一出 `with` 就是废的，那种「拿到手就坏」比找不到更难查。
- `identify()` 本身没动：它是公共「纯身份数据」口径，不该替所有调用方多读一次
  `NativeWindowHandle`。

### 3. `locator.find_one` 支持直接给条件（老包 `SearchControl` 的对应物）

```python
locator.find_one(win, name='保存', found_index=2)
locator.find_one(win, sub_name='确定', depth=1)
locator.find_one(win, regex_name=r'^确定$', found_index=-1)
```

按复核意见，`SubName` / `RegexName` / `foundIndex` **没有**并进 `find_first`：它们下推不了，
并进去会毁掉「`find_first` = 一次 `FindFirst`」这条被 0.2.18 校准过的对表口径。做成独立入口，
复用 `locator` 已有的 `Level` / `matches` / `_pick` 语义：

| 条件 | 代价 |
|---|---|
| 精确条件 + `found_index=1` | 一次 `FindFirst` 往返，与 `find_first` 同价 |
| `sub_name` / `regex_name` / `found_index != 1` | 必然整批拉回（`find_all`）再本地筛，高一档 |

顺带修一个静默坑：`control_type_id()` 对未知类型名**返回 0 而不是抛**（老包是 `KeyError`），
条件会被悄悄丢掉。现在 `locator.level_of(control_type='NoSuchType')` 明确抛 `LocatorError`。

### 4. 三处口径修正

- **README 主表**「按标题拿窗口」还停在 0.2.19 之前的 `FindFirst(Children)` 口径（10.6 ms），
  已改成「先走 Win32 句柄快路 1.3~1.8 ms」。
- **导航反例标明 provider 相关性**：我们机上 WinForms 是「`last_child` 慢 3×」；复核机上自建
  Win32 HWND Proxy 靶窗方向相反（`last_child` 161.6 ms vs `children()[-1]` 2533.6 ms，快 15.7×）。
  所以「要末子用 `children()[-1]`」是 WinForms 场景建议，**不是普遍规律**，该按目标程序的
  provider 各测一次再定。
- **`is_data_valid_for_form` 口径**：只有读不到（NULL）才回 `True`；provider 明确返回 `False`
  照报 `False`。普通 Button 回 `False` 只说明「它不是表单字段」，不是校验失败。
- 对外引述 0.2.22 的功能提交应是 `21ca2ace`，不是之后只动 bench/发布脚本的 `a6cbe85`。

### 5. 门禁与验收

- 源码树：**1402 passed / 29 skipped / 323 subtests passed**（新增 33 条：24 单测 + 9 真机）
- 发布树 `D:\\spycore` 独立跑：**357 passed**，末尾版本守卫 `version = "0.2.24"`
- `pyflakes spycore` 干净
- 干净 venv（`D:\\DoubaoOut\\venv-spycore-0224`）两套冒烟：新版面 4 项 + 通用 14 项全过
  （`find_top_window` 六个键、`hwnd=3477720`、`as_element.same=True`、`find_one` 精确/子串都拿到 `BTN`、
  未知控件类型抛 `LocatorError`）
- 轮子 165,086 B，31 个文件，无 `*.egg-info` / `bench/` / `*.md`

安装：`pip install spycore-0.2.24-py3-none-any.whl`
"""


def call(method, url, data=None, headers=None, raw=None):
    req = urllib.request.Request(url, method=method, data=raw if raw is not None else
                                (json.dumps(data).encode() if data is not None else None))
    req.add_header('Authorization', f'Bearer {TOKEN}')
    req.add_header('Accept', 'application/vnd.github+json')
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=180) as resp:
        body = resp.read()
        return json.loads(body) if body else None


target = {'target_commitish': COMMIT} if COMMIT else {}
rel = call('POST', f'https://api.github.com/repos/{REPO}/releases', {
    'tag_name': TAG,
    'name': TAG,
    'body': BODY,
    'draft': False,
    'prerelease': False,
    **target,
})
print('release id', rel['id'], rel['html_url'])

name = os.path.basename(WHEEL)
with open(WHEEL, 'rb') as fh:
    blob = fh.read()
print('wheel', name, len(blob), 'B')
# release asset 上传必须用响应里的 upload_url（uploads.github.com）；走 api.github.com 会 404。
asset = call('POST',
             rel['upload_url'].split('{')[0] + f'?name={name}',
             headers={'Content-Type': 'application/octet-stream'}, raw=blob)
print('asset id', asset['id'], asset['size'], 'B')
print('done', TAG)
