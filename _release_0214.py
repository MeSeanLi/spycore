# -*- coding: utf-8 -*-
"""建 0.2.14 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0213.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.14'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.14-py3-none-any.whl'

BODY = """按第三方独立复核的 6 条建议逐条处理：2 件真问题、4 处文档口径。没有新增 API，只有两处行为修正。

## 一、修掉的两处真问题

### 1. 拟人点击末尾多动了一次

`_move_human()` 走完轨迹时，最后一步 `factor = ease(1) = 1` **已经精确落在目标点**，但 `click()`
之后又无条件 `move_to(x, y)` 补了一次。结果是每次拟人点击 **18 批 `SendInput` / 19 个事件**，
最后一次移动完全多余。

改法：`_move_human()` 返回「光标是否已精确落点」，`click()` 只在**没落点**时才补移动。
现在默认档（16 步 / 0.10 s）是 **17 批 / 18 个事件**，真机复跑确认；直连档仍是 2 批 / 3 事件。

### 2. 动作层静默丢弃 `human` / `hold`

`actions.click(el, human=True)` 在元素有 `Invoke`（或 `LegacyIAccessible.DoDefaultAction`）时走模式
路径、不碰鼠标，这在设计上是对的——但以前**一个提示都不给**。调用方拿到返回值 `'Invoke'`，
以为刚才那一下带拟人轨迹，实际一次鼠标都没动。

改法：`human` / `hold` 非默认且走了模式路径时，给一条 `RuntimeWarning`，**每个 runtime 只报一次**，
批量点击不刷屏；默认参数不报。返回值保持不变（仍是路径名，方便日志分层）。

```
用户可见文案：
actions.click 走了 Invoke 模式路径：human/hold 只对坐标回退有意义，
本次传的拟人轨迹与按住时长没有生效（要真走鼠标请用 input.click）
```

这也符合本层一贯的规矩：**降级路径必须自己说出来，不许伪装成正常**。

## 二、按复核意见修正的四处文档口径

| 原来的说法 | 修正后 |
|---|---|
| 默认「一次 `SendInput` 直接到位」 | 「一次移动 + 一次合批 `SendInput`（同一批带 down/up）」，2 批 3 事件 |
| 「落点误差 ≤1 px」 | 「**每轴** ≤1 px」（欧氏最大 1.414 px，归一化取整造成） |
| 动作层归因表只给四个数 | 补测试机 / 起点定义 / 中位口径，并加入第三方第二组数字（`simulateMove` 43.9 / 473 / 302 ms 随起点变化），明说「引用请带起点或只记量级」 |
| `wait_change(interval>0)` 未提定时精度 | 注明 Windows 定时精度使实际步长偏粗：设 1 ms 实测 ~1.9 ms，k 次累计会偏长 |

## 三、门禁与证据

| 项 | 结果 |
|---|---|
| `pytest tests` | **1224 passed / 29 skipped / 323 subtests**（新增 2 条告警单测；修正 2 条按旧口径写的步数断言） |
| `pyflakes spycore` | 干净 |
| `bench/api_tour.py` | **104 项，FAIL 0** |
| 发布树 `D:\\spycore` | 202 passed |
| 干净 venv（`venv-spycore-0214`，只装本轮子） | 真机冒烟 **14/14 PASS** |
| 真机行为复核 | 拟人点击 17 批/18 事件、直连 2 批/3 事件；`actions.click(btn, human=True)` → 返回 `Invoke` + 1 条告警，第二次 0 条 |

轮子：`spycore-0.2.14-py3-none-any.whl`，**133,221 B**，
SHA256 `0AD81C1525F9D153C9AC6B8068581FC0C75ED72B66BC5AF3DFE411321C424A2F`。

## 四、升级建议

- 用到 `input.click(human=True)` 的：纯赚一次 `SendInput`，无需改代码。
- 用到 `actions.click(..., human=/hold=)` 的：**留意新出现的 `RuntimeWarning`**——它说明你之前那些
  参数一直没生效。要真走鼠标轨迹，改用 `input.click(x, y)` / `input.click_center(rect)`。
- 文档里引用过「一次 SendInput」「≤1 px」「52×」这类数字的，按上面的新口径同步。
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
