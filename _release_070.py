# -*- coding: utf-8 -*-
"""建 0.6.0 的 Release 并上传轮子 + sdist（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_070.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.7.0'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
ASSETS = [
    r'D:\ControlCatcher\dist_pkg\spycore-0.7.0-py3-none-any.whl',
    r'D:\spycore\dist_sdist\spycore-0.7.0.tar.gz',
]

BODY = """## 0.7.0 — 每条降级路径都自己留痕

这一版只做一件事：**让「慢」和「错」分得开**。UIA 里为快而设的几条快路（96 DPI 免钉
上下文、句柄反查、一次 Descendants 探候选、模式动作、类型库落盘缓存）失效时**不抛
异常**，表现只是变慢或结果略差——历史上 `rect` 落后 10% 那次就是查了半天「性能」。

### 新增 `spycore.uiapp.diag`

| 名字 | 用途 |
|---|---|
| `record(reason)` | 记一笔降级。**永不抛**，线程安全 |
| `counters()` | 当前计数快照（拷贝） |
| `total()` | 总次数：为 0 说明这一段全程走快路 |
| `reset()` | 清零，长跑业务分段统计用 |
| `describe(key)` | 键 → 人话；未登记的键会明确说「未登记」 |
| `REASONS` | 全集，9 条 |

九条埋点：模式动作被拒、退坐标点击、comtypes 快路失败、类型库缓存未命中 / 不可写、
句柄反查失败、探候选退逐层、多屏 DPI 不一致 / 判不出来。DPI 那两条只在**掉下快路
那一刻**记一笔，不在 2 秒 TTL 热路上反复涨数。

### 门禁双向对齐（这才是重点）

`tests/test_diag.py` 10 条，其中两条扫源代码 AST：

- 埋了的键**必须**在 `REASONS` 里（防「加了埋点忘了登记」）；
- `REASONS` 里的键**必须**真有人埋（防「登记了没埋」的假承诺）。

还有真路径测试：Tk 靶窗上点一次按钮，若退坐标点击就必须涨 1，走模式路径就不许涨——
口径串了立刻红。

### 验收

| 项 | 结果 |
|---|---|
| 源码树全量门禁 | **1585 passed / 30 skipped / 409 subtests** |
| 发布树（本仓库） | **536 passed / 80 subtests** |
| `twine check`（轮子 / sdist） | 均 **PASSED** |
| 干净 venv 从 sdist 装 → 冒烟 | **33 项全过** |
| 公开面 | 29 模块 / 235 名字（新增 1 模块 6 名字，无改名无删除） |

### 已知未了

- 多屏**混合缩放真机**数据仍未取得（本机改单屏缩放需注销才生效，三种提交方式都不提交）。
- PyPI 无凭据，只走 GitHub Release；CI 因 token 缺 `workflow` 作用域仍推不上去。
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
