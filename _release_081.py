# -*- coding: utf-8 -*-
"""建 0.8.1 的 Release 并上传轮子 + sdist（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_081.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.8.1'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
ASSETS = [
    r'D:\ControlCatcher\dist_pkg\spycore-0.8.1-py3-none-any.whl',
    r'D:\ControlCatcher\dist_sdist\spycore-0.8.1.tar.gz',
]

BODY = """## 0.8.1 — 第二轮独立复验的两条一般级缺陷清零

第三方独立验收在 0.8.0 上报回 5 条：2 条一般级缺陷、1 条计量口径、2 条建议。
这一版把两条缺陷修到源头，一条口径写清，两条建议落地。公开面一个名字都没动
（仍 29 模块 / 235 名字），改动集中在元素失效判据上。

### `same(死, 死)` 不再回 True（S2-1）

`CompareElements` 对「两边是同一个已销毁指针」老实回 True，走不到「判等失败再探句柄」
那条分支，于是「两个都死了」被判成「相等」。现在 `same()` 在调 `CompareElements`
**之前**先验双方活性，任一已死即抛 `UiaStale`。

### 销毁后 `is_enabled` 不再静默 True（S2-2）

0.8.0 的判据是「这条属性以前读到过非空值」，而 `is_enabled=True` 恰恰是**不空的
默认值**，触发不了它。现在读前无条件探句柄，不看读到的值空不空。

### 先销毁再读第一次也不再静默（S3-1）

0.8.0 挂在「以前读到过」上，这条路会漏。判据改成与是否读过无关：每次读属性、读
`rect` 之前都探一次 `IsWindow(NativeWindowHandle)`。代价实测可控 —— 探针本身
**0.8 µs/次**，而同一元素原生读一次属性是 **102.9 µs**，即 +0.8%：
`name` 109.0 µs vs 老包 107.2 µs、`is_enabled` 125.1 µs vs 老包 115.3 µs。

### `find_first_name` 1.408× 是范围不对等，不是退化（S2-3）

老包 `Exists(0)` 只搜一层（`searchDepth=1`），`find_first` 默认 `depth=None` 搜整棵
子树。同范围复测 **1.068×**（0.7.0 与 0.8.0 各量一次，结论一致）。README「测量陷阱」
一节已写清，要贴身比就用 `find_first(..., depth=1)`。

### 更正 0.8.0 章标反的比值（S3-2）

正确为连续调用 `Invoke` 0.774×、`SetValue` 0.834×、`Toggle` 0.603×。

### 顺手修掉两条测试自身的环境依赖

- `test_events_live` 两条「短超时」用例原来假定这 50 ms 内没人动焦点；本机常年有
  别的自动化在跑，会假红。改用 `predicate=lambda _e: False` 过滤噪音，超时变成确定事件。
- `test_invalid_arg_retry` 的替身原来对**任何** `Current*` 都回 50000，导致
  `NativeWindowHandle` 也回一个不存在的句柄、被判「已销毁」。替身改成只拦被测属性
  （真实 provider 对非窗口元素回 0）。

### 验收

| 项 | 结果 |
|---|---|
| 源码树全量门禁 | **1595 passed / 30 skipped / 410 subtests**（pyflakes OK、死属性 0 处） |
| 发布树（本仓库） | **546 passed / 80 subtests** |
| `twine check`（轮子 / sdist） | 均 **PASSED** |
| 干净 venv 从 sdist 装 → 冒烟 | **37 项全过**（含真 HWND 销毁判据） |
| 公开面 | 29 模块 / 235 名字（一个名字都没动） |

### 已知未了

- PyPI 无凭据，只走 GitHub Release；CI 因 token 缺 `workflow` 作用域仍推不上去。
- 1.0.0 前还需一轮独立复验（本轮四条按报告改完，尚未由第三方复跑）。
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
