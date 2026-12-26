# -*- coding: utf-8 -*-
"""建 0.2.21 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0221.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.21'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.21-py3-none-any.whl'

BODY = """## 0.2.21 — 修「版本号报错版本」的真事故 + 迁移指南 + `find_first` 命中即停

### 1. `__version__` 优先 `*.dist-info`（真事故，不是假想）

干净 venv 里装的是 0.2.21 轮子，但从源码目录起进程时 `__version__` 报 **0.2.18**。
原因不在轮子，而在**源码树旁边残留的 `spycore.egg-info`**：它以「当前目录」的形式混进
`sys.path`，被 `importlib.metadata` 当成一个发行版先找到，里面写的是上一次构建的旧版本。

现在规则写死：**有 `*.dist-info` 就听 dist-info，只有 `egg-info`（`pip install -e .`）
才退回去**，两者都没有才是 `0.0.0+source`。源码树里那个残留 `spycore.egg-info` 已删。

验证（同一个 venv，两种起法）：

- 从 `D:\\DoubaoOut`（非源码目录）起：`0.2.21` ✓
- 从 `D:\\ControlCatcher`（源码目录）起：修复前 `0.2.18` ✗ → 修复后 `0.2.21` ✓

### 2. 新增 `MIGRATION.md`

从 `uiautomation` 迁过来的逐条对照：拿窗口 / 找控件 / 读属性 / 动手 / 线程与 COM。
配 `tests/test_migration_doc.py` 校验：文档里出现的每个 `quick.*` / `actions.*` / `input.*` /
`ctrl.*` 符号都必须真的存在，写错就红 —— 文档写错 API 名比没文档更糟。

### 3. `find_first(depth>=2)` 命中即停

原来是「把整批命中都裁一遍再取首项」，400 个命中就是 400 次父链往返。改成逐个判层、
第一个在范围内就返回；单测钉住「只走必要的那几跳」（首个命中在第 2 层就只走 2 跳、
首个超层则继续看下一个）。

### 门禁与冒烟

- `pytest tests`：**1309 passed / 29 skipped / 323 subtests passed**（0.2.21 是 1299，本轮 +10）
- 新增：`tests/test_version_meta.py` 5 条、`tests/test_migration_doc.py` 3 条、
  `tests/test_find_depth.py` 2 条早退用例
- `pyflakes spycore` 干净
- 发布树独立跑：**264 passed**（0.2.21 是 259，多带 2 个测试文件）
- 干净 venv（`venv-spycore-0221` 新建）装轮子冒烟 **14/13 PASS**，`__version__` 读作 `0.2.21`
- 轮子 146,794 B，包内无任何 `*.egg-info`（已核查 zip 名单）

安装：`pip install spycore-0.2.21-py3-none-any.whl`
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