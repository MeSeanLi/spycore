# -*- coding: utf-8 -*-
"""建 1.0.0 的 Release 并上传轮子 + sdist（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_100.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v1.0.0'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
ASSETS = [
    r'D:\ControlCatcher\dist_pkg\spycore-1.0.0-py3-none-any.whl',
    r'D:\ControlCatcher\dist_sdist\spycore-1.0.0.tar.gz',
]

BODY = """## 1.0.0 — 到 1.0 了

公开面（**29 模块 / 235 名字**）自本版起冻结：1.x 内只加、不改名、不删；要动就等 2.0。
这一版没有新功能，只有第三轮独立复验两条建议的对账，以及把「1.0 意味着什么」写清楚。

### 敢说 1.0 的依据：三轮别人给我打分

功能不再靠自测自证，而是另一个 AI 在**自己干净 venv、自己写 Win32 靶窗、自己写用例**下接力验收：

| 轮次 | 被验版本 | 结论 | 报回问题 | 处置 |
|---|---|---|---|---|
| 第一轮 | 0.7.0 | 不够 1.0 | 1 严重 + 3 一般 + 2 建议 | 0.8.0 逐条闭环 |
| 第二轮 | 0.8.0 | 不够 1.0 | 2 一般（`same(死,死)`、销毁后 `is_enabled`）+ 1 口径 + 2 建议 | 0.8.1 逐条闭环 |
| 第三轮 | 0.8.1 | **够 1.0.0** | 严重 0 / 一般 0 / 建议 2 | 本版闭环 |

第三轮实测（对方数字）：`same` 三态 + 三条销毁路径全 PASS；未预读即销毁也抛 `UiaStale`；
非窗口元素 1,000 次读零误报、空名窗口 200 次读零误报；杀进程老路仍 `UiaStale`；
连续列 14 项无 ≥1.2×（`name` 1.006×、`is_enabled` 1.005×、`rect` 1.009×）；
`find_first` 同范围 1.009×、默认深度 1.007×。

### 本版改的两条（都是文档/构建口径，不是功能缺陷）

- **README 补门禁口径与环境前提**：发布树 546 条要先起两个靶窗才跑得动；`test_events_live`
  / `test_diag` 用到 `tkinter`；`test_uiapp_core` 老用例里的 `ctypes.COMError` 在
  Python 3.13 已移除。sdist 不带 `tests/` 全集，所以「546」只能在仓库里复跑。
- **公开面快照不再锁 `__version__` 取值**：sdist 里的 `api_surface.txt` 版本行是
  `'0.0.0+source'`，装过包的 venv 读同一份源码会变成 `'0.8.1'`，曾让门禁误红。
  现在比对时两边都剔掉这一行，但仍要求各恰好一行（名字与说明照旧逐字节比）。

### 1.0 的门槛就四条，全部可复跑

1. 公开面冻结 + 机器快照门禁；
2. 同口径 A/B 不弱于 `uiautomation 2.0.29`（连续 / 间断分列报，附忙率）；
3. 每条降级路径自己留痕，不把「读不到」说成「没有」；
4. 独立验收问题清零。

### 验收

| 项 | 结果 |
|---|---|
| 源码树全量门禁 | **1595 passed / 30 skipped / 410 subtests**（pyflakes OK、死属性 0 处） |
| 发布树（本仓库） | **546 passed / 80 subtests**（先起两个靶窗） |
| `twine check`（轮子 / sdist） | 均 **PASSED** |
| 干净 venv 从 sdist 装 → 冒烟 | **37 项全过** |
| 公开面 | 29 模块 / 235 名字（冻结） |

### 已知未了

- PyPI 无 token，分发只走 GitHub Release；CI 因 PAT 缺 `workflow` 作用域推不上去。
"""


def call(method, url, data=None, headers=None, raw=None):
    req = urllib.request.Request(url, method=method, data=raw if raw is not None else
                                (json.dumps(data).encode() if data is not None else None))
    req.add_header('Authorization', f'Bearer {TOKEN}')
    req.add_header('Accept', 'application/vnd.github+json')
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=300) as resp:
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

for path in ASSETS:
    name = os.path.basename(path)
    with open(path, 'rb') as fh:
        blob = fh.read()
    print('uploading', name, len(blob), 'B')
    asset = call('POST',
                 rel['upload_url'].split('{')[0] + f'?name={name}',
                 headers={'Content-Type': 'application/octet-stream'}, raw=blob)
    print('asset id', asset['id'], asset['size'], 'B', asset['name'])
print('done', TAG)
