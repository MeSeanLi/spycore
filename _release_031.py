# -*- coding: utf-8 -*-
"""建 0.3.1 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_031.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.3.1'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.3.1-py3-none-any.whl'

BODY = """## 0.3.1 — 公开面改全包扫描（修 0.3.0 自己留下的两个盲区）

0.3.0 冻结的其实是**一张手写的 13 个模块白名单**，不是整个包。这些问题由包的第一
个真实消费者（GlobalControlSpy 产品线）在跟版评审里点出来，逐条复现后确认成立。

### 盲区一：白名单之外全裸奔

产品 100% 依赖的 `spycore.uiapp.locator`（`walk` / `diagnose` / 8 个诊断常量）、
`spycore.atomic`、`spycore.verdict`、`spycore.uiapi.*`、`spycore.uiapp.runtime`、
`spycore.uiapp.patterns` 都不在快照里——**公开面没盖住真正在用的东西**。

现在模块范围靠 `discover_modules()` **全包扫描**得出，白名单删除。新加模块不会被
漏掉，只会被要求表态。

### 盲区二：模块级常量被取数逻辑整类滤掉

0.3.0 用 `obj.__module__ == 模块名` 过滤「本模块定义的」，副作用是所有
dict / frozenset / int 常量消失——`PROPERTY_IDS`、`PROPERTY_NAME_PIDS`、
`CONTROL_TYPE_LEGACY_IDS`、`CONTROL_TYPE_LEGACY_NAMES`、`ELEMENT_VALUED_PIDS`、
`PATTERN_IDS` 全在列。现在**表面以 `__all__` 为准**，常量由类型与摘要自动描述
（`dict 常量（12 项）`、`int 常量 = 400`）。

### 三种表态

| 写法 | 含义 |
| --- | --- |
| `__all__ = [...]` | 这些名字是对外承诺 |
| `__all__ = ()` | 显式「内部模块，别用」 |
| 没有 `__all__` | 缺陷，门禁红 |

内部模块只有三个：`spycore.uiapp.metrics`、`spycore.uiapp.typelib`、
`spycore.uiapp.worker`。

### 补的 `__all__`

`locator`(16)、`live_access`(21)、`verdict`(5)、`com_runtime`(4)、`patterns`(4)、
`runtime`(3)、`uiapi.walk`(3)、`uiapi.session`(2)、`uiapi.cache_walk`(1)、
`uiapi.guard`(1)，共 60 个名字此前「能用但没承诺」，现在进承诺；
`props` 补 5 个常量，`patterns` 补 `PATTERN_IDS`。

### 文档化的导入承诺

- `from spycore.uiapp.actions import apply`（全路径，推荐）与
  `from spycore.uiapp import actions`（包内子模块）**两种都长期有效**，
  模块路径不会悄悄改名。
- `spycore` 顶层那 15 个名字是 `live_access` / `com_runtime` 的再导出，
  **顶层是推荐入口，原模块路径作为等价长期入口保留**，没有废弃时间表。
- 破坏性变更清单补一条：把公开模块改成内部（`__all__ = ()`）也算 MAJOR。

### 门禁

- 源码树：**1549 passed / 30 skipped / 331 subtests**
- 发布树独立跑：**500 passed / 3 subtests**
- `pyflakes` 干净；死属性门禁命中 0 处
- 干净 venv 只装轮子冒烟：**14/14 全过**（其中公开面两条改成轮子内全包扫：
  28 个模块都有显式 `__all__`、227 个名字 / 25 公开 / 3 内部）
- 门禁从 3 条变 4 条：新增「内部模块清单固定」与「模块数/名字数有下界」，
  防的正是「扫了个空还报绿」

### 结果

13 个模块 / 149 个名字 → **28 个模块（25 公开 + 3 内部）/ 227 个公开名字**。

Apache-2.0。运行时只依赖 `comtypes` 与 `psutil`。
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
