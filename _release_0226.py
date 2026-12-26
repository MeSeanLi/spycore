# -*- coding: utf-8 -*-
"""建 0.2.26 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\Python314\\python.exe D:\\spycore\\_release_0226.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.26'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.26-py3-none-any.whl'

BODY = """## 0.2.26 — 坐标点击的落点精度（一个真 bug），外加把冷启动的账补上

### 1. 坐标点击以前会偏 0~3 像素，现在像素级精确

`SendInput` 的 `MOUSEEVENTF_ABSOLUTE` 要把像素换算成 0~65535 的比例。在 3840×1080 的
双屏虚拟桌面上，这个换算**系统性偏移**。2026-12-27 逐点标定（6 个采样点 × 5 次）：

| 定位方式 | 精确命中 | 单次耗时 |
|---|---|---|
| `SendInput` 绝对坐标（0.2.25 及以前） | **2/6** | 0.86~3.38 ms |
| `SetCursorPos`（0.2.26 起默认） | **6/6** | 0.93~1.33 ms |

症状很隐蔽：点 168 落在 167、点 1919 落在 1920，点 100 和 1920 那一列干脆不中。**点 1 px
宽的树分隔条、单像素边框会点空，而且不报错。**

```python
input.move_to(168, 163)             # 精确落点（0.2.26 起默认走 SetCursorPos）
input.move_to(168, 163, raw=True)   # 仍要 SendInput 绝对坐标（Raw Input 场景）时显式声明
```

`raw=True` 保留旧路的唯一理由是：少数游戏/驱动级钩子只认 `SendInput` 产生的输入流，
`SetCursorPos` 不进 Raw Input。代价就是那 0~3 px。拟人轨迹每步走同一处，因此一并对齐；
`click()` 的按键事件本身不带坐标（`dx/dy` 只在带 `MOVE` 标志时才有意义），这点不变。

同一动作的端到端对照（移动光标 → 点中按钮 → 计数 +1）：本层 **2.08~6.5 ms**，
老包 `Control.Click(waitTime=0)` **197.73 ms**（差在它逐段挪光标再硬等 0.05 s）。

### 2. 冷启动与导入：把数摆出来

干净 venv 同口径（`venv-spycore-0225` 装 0.2.25 轮子 vs `venv-orig` 装 `uiautomation 2.0.29`），
两栈交替各 5 次取中位，**含本层主动付的 `warmup()` 54.5 ms**：

| 阶段 | 本层 | 老包 | 比值 |
|---|---|---|---|
| `import` | 159.6 ms | 188.8 ms | **0.85** |
| 找顶层窗口 | 6.0 ms | 62.7 ms | **0.10** |
| 找子控件 | 5.3 ms | 5.8 ms | 0.91 |
| 栈内合计 | 299.0 ms | 326.2 ms | **0.92** |
| 整进程墙钟（体感） | 426.5 ms | 448.0 ms | **0.95** |

找窗口快 10 倍的原因很直白：老包 `WindowControl(searchDepth=1, Name=...)` 走通用逐窗搜索，
本层走 `FindWindowW` 快路。那 54.5 ms 的 `warmup()` 是**自愿**付的（多线程并发前先绑类型库），
单线程一次性脚本可以省。

### 3. 动作层：小样本会造出「假落后」

`bench/action_latency.py` 每场景只有 8 个样本，`invoke_verify` 一度给出 new 1.394 vs old 1.031
（1.35×，像落后 35%）。改成 120 次 × 3 轮交替后回到 **new 1.495 vs old 1.512 = 0.99×**。
所以那张表只适合看量级与有无，别拿单场景 8 样本下「谁慢」的判词。这条已写进脚本的 docstring
当第二道警戒。

### 4. 门禁与验收

- 源码树：**1419 passed / 31 skipped / 323 subtests passed**（0.2.25 是 1417）
- 发布树 `D:\\spycore` 独立跑：**375 passed**，末尾版本守卫 `version = "0.2.26"`
- `pyflakes spycore` 干净（新增的三个标定脚本也干净）
- 干净 venv（`D:\\DoubaoOut\\venv-spycore-0226`，只装轮子 + comtypes + psutil）真机冒烟 **9/9**：
  版本号、归一化往返像素精确、`move_to` 三点精确命中 `[(100,300),(168,163),(1919,500)]`、
  `raw=True` 仍可移动、`click_center` 计数推进、0.2.25 的判零三入口不漏、`drag` 负值被拒、
  `actions.click` 签名不变
- 轮子 170,591 B，31 个文件，无 `*.egg-info` / `bench/` / `*.md`

### 5. 新增的可复跑基准

`bench/startup_latency.py`（冷启动分段）、`bench/micro_invoke.py`（单点微基准，120 次）、
`bench/click_semantics.py`（点击语义核对，`--force-point` 做同口径坐标对照）。
三个都不进轮子，随仓库发。

安装：`pip install spycore-0.2.26-py3-none-any.whl`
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
