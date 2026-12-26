# -*- coding: utf-8 -*-
"""建 0.2.20 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0220.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.20'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.20-py3-none-any.whl'

BODY = """## 0.2.20 — `find_all` / `find_first` 支持 `depth`

补齐与老包 `searchDepth` 对等的能力。不传 `depth` 的老调用零影响（`scope` 默认值不变，有单测钉住）。

```python
win.find_all(control_type=control_type_id('Group'), depth=1)   # 只看直接子级
win.find_first(depth=1, automation_id='BTN')                    # 等价于老的 searchDepth=1
```

### 两条路径，代价完全不同

- `depth=1` → 直接换成 `scope=Children`，provider 只吐一层，**不做任何裁剪**。
- `depth>=2` → 仍发 `Descendants`，再按**父链**裁剪（每命中一项、每层一次跨进程调用）。
  **这是正确性过滤，不是加速器**：命中面大时反而更贵。

### 真机实测（WinForms 批量靶，426 元素，20 GroupBox × 20 Label）

| 调用 | 结果数 | 耗时 |
|---|---|---|
| `find_all(control_type=Group)` | 20 | 1698 ms |
| `find_all(control_type=Group, depth=1)` | 20 | **87.8 ms（19×）** |
| `find_all(control_type=Group, depth=2)` | 20 | 1590 ms |
| `find_all(control_type=Text)` | 400 | 1510 ms |
| `find_all(control_type=Text, depth=1)` | **0**（Label 不是直接子级） | **47.5 ms** |
| `find_all(control_type=Text, depth=2)` | 400 | 2521 ms（比不裁还慢） |
| `find_first(depth=1, control_type=Text)` | `None` | — |

**结论：`depth=1` 是真提速（大树上十几倍），`depth>=2` 只买语义不买速度。**

`depth` 传 `0` / 负数 / 浮点 / 字符串 / `True` 一律在**发出查找之前**抛 `ValueError`
（不许先跑一次真查找再报错，有单测钉住「一次查找都没发」）。

### 门禁与冒烟

- `pytest tests`：**1299 passed / 29 skipped / 323 subtests passed**
- 新增 `tests/test_find_depth.py` 15 条（纯假对象不碰 COM，含「depth=1 一次父链都没走」
  「非法 depth 在碰 runtime 前就抛」）、`tests/test_find_depth_live.py` 4 条（靶窗不在自动 SKIP）
- `pyflakes spycore` 干净
- 干净 venv（`venv-spycore-0220`，新建）装轮子冒烟 **14/13 PASS**，另在干净 venv 里真机复核
  `depth=1 Group` = 20、`depth=2 Text` = 400
- 轮子 145,252 B

安装：`pip install spycore-0.2.20-py3-none-any.whl`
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
# 注意：release asset 上传必须用响应里的 upload_url（uploads.github.com）。
# 走 api.github.com/repos/.../releases/{id}/assets 会返回 404，0.2.18 首发踩过。
asset = call('POST',
             rel['upload_url'].split('{')[0] + f'?name={name}',
             headers={'Content-Type': 'application/octet-stream'}, raw=blob)
print('asset id', asset['id'], asset['size'], 'B')
print('done', TAG)