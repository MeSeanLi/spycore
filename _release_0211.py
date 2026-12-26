# -*- coding: utf-8 -*-
"""建 0.2.11 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0211.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.11'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.11-py3-none-any.whl'

BODY = """补上「动作层」这块一直没量的账，并把等待原语补齐。

## 为什么

前面几版量的都是「看」（建树、读属性）。真正用 UIA 干活还有「动」：`Invoke`、`Toggle`、
`SetValue`、鼠标点击。这一层有个不容易发现的坑：**UIA 的动作是异步的**，`Invoke()` 返回时
界面还没变，所以「点一下用了多久」必须拆成两个数——动作调用本身多久返回、从调用到在界面上
看见结果多久。

量出来一件事：`uiautomation` 的每个动作末尾都有一句 `time.sleep(waitTime)`，`waitTime` 默认
`OPERATION_WAIT_TIME = 0.5`（`InvokePattern.Invoke`、`TogglePattern.Toggle`、
`ValuePattern.SetValue`、`Control.Click` 全都有）。所以**老包开箱每次动作 503 ms 级**——
界面 2 ms 就变完了，它照样睡满 500 ms。

## 新增

- `bench/action_target.ps1`：WinForms 动作靶窗（`COUNT`/`BTN`/`CHK`/`EDT`，点一次计数 +1，
  动作生效可验证），随包发布，任何人都能自己复跑这套数字。
- `bench/action_latency.py`：7 个场景的动作基准，每个场景都分开报「调用」与「等到看见」，
  支持 `--stack new|old`、`--old-nowait`（老包传 `waitTime=0` 拿掉那 500 ms）、`--rounds`。
- `wait.wait_change(read, base)` / `wait.wait_value(element, expected)`：动作前取基线、动作后
  等它变，**返回实际等了多久**；超时抛 `UiaTimeout`，消息里带耗时与轮询次数；默认
  `interval=0` 紧凑轮询（读一次缓存属性约 0.15 ms）。这是「动作之后怎么等」的正解：
  等一个便宜的事实，而不是猜一个固定时长。

## 实测（同机空载，3 轮 × 20 次取中位）

| 场景（合计 = 调用 + 等到看见） | spycore | 老包 `waitTime=0` | 新/老 | 老包开箱 | 新/老 |
|---|---|---|---|---|---|
| `Invoke` 调用本身 | **0.79 ms** | 1.09 ms | **0.72×** | 503 ms | **0.002×** |
| `Invoke` → 计数 +1 | **2.46 ms** | 2.87 ms | **0.86×** | 503.5 ms | **0.005×** |
| `Toggle` → 状态翻转 | 2.98 ms | 2.73 ms | 1.09× | 504.5 ms | 0.006× |
| `SetValue` → 读回一致 | **2.98 ms** | 3.51 ms | **0.85×** | 503.4 ms | 0.006× |
| `Toggle` 后立刻读状态 | **2.54 ms** | 2.86 ms | **0.89×** | 504.3 ms | 0.005× |
| 鼠标真实点击 → 计数 +1 | **2.69 ms** | **115 ms** | **0.02×** | 616 ms | 0.004× |

两点如实说：① 去掉老包那 500 ms 睡眠后，两栈**基本持平**（0.72×~1.09×，`Toggle` 那 1.09×
逐轮 2.30/4.49/2.97 vs 2.89/2.73/2.73 区间重叠），不是「全面碾压」；② 唯一的大差在鼠标点击——
老包 `Control.Click` 默认 `simulateMove=True`，分很多小步平滑移动光标、每步都睡，实测 110 ms
起步，本层 `input.click_center` 直接定位 2.7 ms。

## 真机证据

- 门禁：`1182 passed, 29 skipped, 323 subtests passed`（pyflakes + 全量回归）
- 公开 API 巡游 `bench/api_tour.py`：93 项 **FAIL 0**
- 新增 5 条单测覆盖 `wait_change` / `wait_value`：返回实际耗时、`interval=0` 一次就中不睡、
  超时消息带 `what`、`ValuePattern` 读回按字符串比较（传 `5` 也能等到 `'5'`）

## 兼容性

无破坏性变更。只多了两个函数（`wait.wait_change` / `wait.wait_value`）与两个 `bench/` 脚本。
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
             f"https://uploads.github.com/repos/{REPO}/releases/{rel['id']}/assets?name={name}",
             raw=blob, headers={'Content-Type': 'application/octet-stream'})
print('asset', asset['id'], asset['browser_download_url'], asset['size'], 'B')
