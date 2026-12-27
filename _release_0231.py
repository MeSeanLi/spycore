# -*- coding: utf-8 -*-
"""建 0.2.31 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_0231.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.31'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.31-py3-none-any.whl'

BODY = """## 0.2.31 — 空载窗口里把账重算一遍，顺手追平唯一落后项

0.2.30 只做到「大部分持平、`children16` 领先」，`rect` 还差 13%。这一版把 0.2.30 的
结论在**机器空下来那段**全部重测，并修掉那一项。

### 1. 库级同口径 A/B（同进程逐次交替）

| 项 | 新栈 / 老包 | 判级 |
| --- | --- | --- |
| `children16`（16 个子级各读 1 属性） | **0.77×** | 领先 |
| `rect` | 1.10× | 持平（绝对值差 11 µs） |
| `name` / `control_type` / `children` / `clickable` / `same` / `focused` | 0.98~1.02× | 持平 |
| `find_first_name` | 0.95× | 持平 |
| `from_point` | 1.08×（p25~p75 1.02~1.15） | 不可判 |

`children16` 的领先不是缓存路，是 walker 本身：16 个子级逐个读一项属性，老包每个
子级都要多一次跨进程往返。

### 2. `rect` 追平：差的不是 UIA 调用，是两段纯 Python

逐段量：裸读 `CurrentBoundingRectangle` 与库内 `rect` 之间差 31 µs，全在包装上 ——
通用 `live_value` + `normalize` 的 VARIANT 往返 ≈16 µs，每次现造 DPI 上下文管理器且
每次都重设 ctypes argtypes ≈15 µs。

改了三处：argtypes 改 import 时配一次；线程已 per-monitor v2 就跳过钉上下文（判定
必须用 `AreDpiAwarenessContextsEqual`，真机 `GetThreadDpiAwarenessContext` 回的是内部
句柄，见过 34、24592，跟 -4 根本不等）；无子树缓存时 `rect` 直接读类型化属性。
余 6 µs，进判级「持平」。

### 3. 首次注册要几十秒就明说

干净 venv 里首次注册焦点事件实测卡了 **76 s** 才返回（平时 4.7 s，第二个订阅 6~12 ms）。
这不是本版引入的（0.2.30 同样会卡），是 comtypes 在本进程现场造事件接口的一次性代价。
两件事：

- 新增 `events.prewarm(timeout=120.0)`：启动时先把这笔代价付掉并记账（返回毫秒），
  之后 `listen` 都是毫秒级；重复调用只回上次的值，失败原样往外抛、不缓存。
- `listen` 超时不再丢裸 `TimeoutError`，改成带指引的 `UiaError`：写清「本进程首次
  注册要现场造接口、常见 4.7 s、最差见过 76 s」，并告诉你放大 `timeout=` 或先调
  `prewarm()`。

实测（干净 venv）：预热 4568 ms，随后注册 288 ms。

### 4. 顺手修的测试假白

按图找点的 4 条真机用例在全量跑时偶发失败 —— 别的用例把靶窗最小化了，`PrintWindow`
拿回全黑图，拿黑图找按钮必然找不到。现在这类用例先看 `IsIconic` 与截图是否全黑，
环境不具备渲染条件就跳过，而不是报一个假失败。

### 5. 顺带说清两件以前的模糊结论

- 桌面名册（29~31 个窗口读 12 个 name）：新栈 111~114 ms，老包 88 ms，但同一脚本
  连跑能差 4 倍；`FindAll` 与 walker 两路在本机只差 2 ms（95.8 vs 97.5）。所以名册
  继续只给复跑脚本 `bench/root_roster_ab.py`，不给倍速。
- 批量属性（21 子级 × 7 属性）空载复测：实时 196~205 ms → 缓存 168~182 ms
  （0.86~0.89×），跨栈老包 194 ms —— 缓存路比老包快约 13%，实时路与老包持平。

### 门禁

- 源码树：**1519 passed / 28 skipped / 327 subtests**
- 发布树（同步后独立跑）：**468 passed**
- `pyflakes spycore`：干净
- 干净 venv 装轮子冒烟：**7/7**（版本、能力导入、按钮矩形、按图找回 18 ms、
  焦点事件「预热 4568 ms / 注册 288 ms」、桌面名册两路口径一致 29 个窗口、读路径 6.7 ms）

Apache-2.0。轮子零第三方依赖，只需要 `comtypes`。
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
asset = call('POST',
             rel['upload_url'].split('{')[0] + f'?name={name}',
             headers={'Content-Type': 'application/octet-stream'}, raw=blob)
print('asset id', asset['id'], asset['size'], 'B')
print('done', TAG)
