# -*- coding: utf-8 -*-
"""建 0.2.12 的 Release 并上传轮子（GitHub REST API）。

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
TAG = 'v0.2.12'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.12-py3-none-any.whl'

BODY = """修掉一个双屏阻断缺陷，补上「按住时长」和「拟人轨迹」两个参数，并把鼠标点击的性能归因拆干净。

## 一、双屏点击坐标（阻断级，0.2.11 及以前一直存在）

`input.move_to` 只发 `MOUSEEVENTF_ABSOLUTE`，**没有** `MOUSEEVENTF_VIRTUALDESK`。Windows 于是把
0~65535 按**主屏**宽度折算，本机双屏 3840x1080 下要 `x=883` 实际落到 `441`——副屏上的控件根本点不到，
主屏坐标也被压掉一半。这是第三方独立复核（自建 Win32 靶窗，不共用我方基线）跑出来的，我方此前的
基准只点过主屏按钮中心，所以一直没暴露。

修法：坐标按虚拟屏归一化，标志位补 `VIRTUALDESK`。实测主屏 `(100,100)/(883,127)/(1910,1070)`、
副屏 `(2000,300)/(3700,900)` 落点误差 <=1 px（归一化取整造成）；把靶窗整体挪到副屏 `x=2300` 后，
`click_center` 与 `actions.click` 各 3/3 命中计数 +1，拟人档、`hold=0.05` 档同样 3/3。

## 二、`wait` 超时的消息兑现承诺

0.2.11 的 README 写了「超时消息里带耗时与轮询次数」，但 `wait_change`/`wait_value` 转调老 `wait_until`
时只报了配置的 timeout。现在统一由 `_timeout()` 组装：

```
UiaTimeout: 等待「计数+1」超时：实际等 0.120s（预算 0.1s）/ 轮询 5 次未成立
```

并把 `elapsed` / `polls` 挂到异常对象上，脚本里可以直接读。另外 `interval=0` 的紧凑轮询原本在未命中时
`sleep(0.0)` 空转，现在轮空 50 次后退到 1 ms、200 次后退到 10 ms 封顶。

## 三、动作参数：`hold` 与拟人开关

- `input.click(..., hold=0.0)` / `click_center(..., hold=...)`：按下到抬起的间隔。老包 `Click()` 里
  写死 `time.sleep(0.05)`，`waitTime=0` 也去不掉——这就是「同语义」下它每次点击仍要多 50 ms 的原因。
  本层默认 0（`SendInput` 合批，一次系统调用），需要长按手感再传。
- `input.set_human_like(enabled, steps=16, duration=0.10)` / `input.human_like(...)` 上下文管理器 /
  单次 `human=True`：**默认关**。关着就是一次 `SendInput` 直接到位；打开后按 smoothstep 分步移动
  光标，起点取当前光标，最后一步精确落点。`actions.click(element, human=..., hold=...)` 一并暴露
  （这两个参数只对坐标回退那条路有意义，`Invoke`/`LegacyIAccessible` 路径无关）。

副屏实测三档（起点距目标 647 px，各 3 次）：直连中位 24 ms / 拟人默认档 128 ms / 直连 `hold=0.05` 52 ms，
全部 3/3 命中。代价可控——`steps` 与 `duration` 都能调，不想要一个 `False` 关掉。

## 四、鼠标点击的归因改成分量拆表

第三方复核指出 0.2.11 README 把这 100 倍差只归给 `simulateMove` 不完整，漏了两份：

| 分量 | 老包 | 本层 |
|---|---|---|
| 尾部硬睡 `waitTime=0.5` | 500 ms | 无 |
| `Click()` 写死 `sleep(0.05)`（`waitTime=0` 也去不掉） | 50 ms | 默认 0，可选 `hold` |
| `simulateMove=True` 平滑移动 | 110 ms（近）~ 411 ms（783 px 远） | 默认直连，`human_like` 打开后 0.10 s |

所以同语义（`simulateMove=False, waitTime=0`）老包 51.8 ms vs 本层 0.97 ms（~52x）；开箱、远处点击
1033 ms vs 1.1 ms。README 已按这张表重写。

## 门禁

- `pytest tests`：**1206 passed / 29 skipped / 323 subtests**（pyflakes 干净、死属性门禁 0 命中）
- `bench/api_tour.py`：93 项 FAIL 0（连跑两轮，第一轮曾在 `locator.find_one` 命中一个正在退出的
  进程 `0x80040201`，判定为环境的陈旧窗口偶发，与我们改的 input/wait/actions 无关）
- 发布树自测 184 passed；新增单测：`MultiScreenFlags` 3、`HoldParameter` 3、`TimeoutDiagnostics` 3、
  `ZeroIntervalBackoff` 4

## 还欠着

- `bench/_probe_props.py` 等 6 件 bench 是否长期随包发布，仍待定。
- 动作延迟基准目前只在本机双屏上跑过，换机器要重测。"""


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
