# -*- coding: utf-8 -*-
"""建 0.2.29 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\Python314\\python.exe D:\\spycore\\_release_0229.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.29'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.29-py3-none-any.whl'

BODY = """## 0.2.29 — 补上老包根本没有的两块：事件订阅、按图找点

这一版不比「谁快」，比「谁能做」。`uiautomation 2.0.29` 既没有事件回调（只能轮询），
也没有截图和模板匹配；这两块现在由 spycore 自己提供，仍然是**零第三方依赖**
（不引 Pillow / OpenCV / numpy）。

### 1. 事件订阅：`spycore.uiapp.events`

一条专用 STA 线程 + `MsgWaitForMultipleObjects` 消息泵，comtypes 实现四类回调
（焦点 / Invoke / 属性变化 / 结构变化），事件进队列，调用方按需取：

```python
from spycore.uiapp import events, quick

with quick.com_apartment():
    bus = events.EventBus()
    sub = bus.listen('focus', None, maxsize=32)     # 焦点是全局事件，target 必须 None
    got = events.wait_for('focus', None, timeout=2)
    sub.close(); bus.close()
```

`Subscription` 提供 `get(timeout)` / `drain()` / `close()` / `received` / `dropped` / `errors`；
事件名可用字符串（共 30 个，`events.EVENT_IDS` 是完整对照表，另有 `ALIASES` / `SCOPES` /
`STRUCTURE_CHANGES`）。`Element` 不能跨线程，所以 target 注册时压成纯数据
（hwnd / automation_id / name / control_type），事件线程里重新解析。

**代价和天花板全部实测，写进文档而不是让人猜**（`bench/events_probe.py`）：

| 项 | 实测 |
| --- | --- |
| `AddFocusChangedEventHandler` 注册 | **363 ms**（UIA 在建全局钩子） |
| 退订 | 6.3 ms |
| Invoke / 结构 / 属性 注册（窗口级） | 2.8 / 1.5 / 1.7 ms |
| 焦点事件投递延迟 | **12.3 ms** |
| 连续 10 次聚焦 | **只收到 1 条**（UIA 合并事件） |
| 不泵消息 | 后续事件一条不来 |

三条限制如实写明：焦点事件是**全局**的（UIA 只给桌面级入口）；事件会合并，**条数不能当次数**；
WinForms/Win32 混合控件走 MSAA 桥**只上报焦点、不来 Invoke 事件** —— 要判断「按钮被点了」
请用状态或像素，不要等事件。

### 2. 按图找点：`capture.Template` / `find_image` / `find_anywhere`

纯 Python 逐像素容差匹配：4 个锚点先筛、再全块比、最后 NMS 去重叠。

```python
from spycore.uiapp import capture

shot = capture.grab_window(hwnd)
tpl = capture.Template.from_shot(shot, rect)       # 从截图抠一块当模板（屏幕坐标）
print(capture.find_image(tpl, shot=shot, tolerance=8, min_score=0.9))
tpl.save('icon.bmp')                               # 模板可存盘复用
capture.find_anywhere_center(capture.Template.from_bmp('icon.bmp'), region=(0, 0, 1920, 1080))
```

实测（双屏 3840×1080，模板 160×32）：

| 场景 | 耗时 |
| --- | --- |
| 窗口 420×220，`step=1` | **16 ms**，score=1.0000，误差 ≤1px |
| 整屏 3840×1080，`step=1` | 1.05 s |
| 整屏 `step=4` | 69 ms（但只对齐整数倍位置） |

所以文档明确写「优先给 `region`」，不吹整屏；`step>1` 只适合粗筛有没有。
顺带补了 `Shot.crop(rect)` 与 `find_image(max_candidates=64)`（最坏耗时有上界）。

### 3. 门禁与验收

- 源码树：**1498 passed / 30 skipped / 325 subtests passed**（新增 4 个测试文件 50 条）
- 发布树 `D:\\spycore` 独立跑：**453 passed**，末尾版本守卫 `version = "0.2.29"`
- `pyflakes spycore` 干净
- 干净 venv（只装轮子 + comtypes）真机冒烟 **6/6**：版本、能力可导入、靶窗按钮 rect、
  按图找回按钮 15 ms / score 1.0000、焦点事件 380 ms 内收到、读路径 5.3 ms
- 轮子 194,979 B

### 4. 仍挂着的一件事

`.github/workflows/tests.yml` 已写好但**仍未推入仓库**：GitHub 拒绝 `.github/workflows/**`
的推送，除非令牌带 `workflow` 作用域（当前经典 PAT 只有 `repo`）。换令牌后一次同步即生效。

安装：`pip install spycore-0.2.29-py3-none-any.whl`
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
