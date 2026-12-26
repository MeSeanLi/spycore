# -*- coding: utf-8 -*-
"""建 0.2.16 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0215.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.16'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.16-py3-none-any.whl'

BODY = """真 bug 修复：**限深 `find_all` 只回 1 条**（0.2.15 及以前一直如此）。

## 问题

`locator.find_all(parent, Level(depth=N))` —— 带 `searchDepth` / `Depth` 的「找全部」——
原来复用的是给 `find_one` 写的那条路：`_bounded_search` 按 `foundIndex`（默认 1）
**收够就早停**。于是：

| 调用 | 期望 | 0.2.15 实际 |
|---|---|---|
| `find_all(searchDepth=5)` | 窗口 5 层内全部命中 | **只回 1 条** |
| `find_all(无 depth)` | 全部命中 | 全部命中 |

同一个函数两种深度参数给出完全不同的语义，调用方拿到 1 条会误判成「窗口里只有一个」。
FlowSo 那侧把 `searchDepth` 固定成 32/14 表达「搜索半径」，正是这条路的典型用法。

## 改法

- `_bounded_search` 新增 `collect_all` 参数；`find_all` 传 `True`：窗口内**全部**命中，
  `foundIndex` 不参与早停。
- `collect_all` 时 raw 视图那趟**必跑**：控件视图只是 raw 的子集（非控件壳层下面的控件
  它看不见），不比对就是少收。两趟取命中多的那一份（一样多时信控件视图，顺序与它一致）。
- `find_one` 与验证链一律仍走 `collect_all=False`，语义**零变化**。

## 真机证据

静态 WinForms 靶窗 `spycore-action-target`（同一棵树，数字稳定）：

| searchDepth | 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| 命中条数 | 5 | 9 | 10 | 10 |
| 耗时 | 34.8 ms | 41.6 ms | 41.8 ms | 42.8 ms |

改前这四个深度**全是 1 条**。命中数随深度单调增长、到树底饱和。资源监视器那类每秒重画的
窗口上数字会浮动（同一次会话见过 923 / 1670 / 2128），只作量级参考，不当基准。

## 门禁

| 项 | 结果 |
|---|---|
| `pytest tests` | **1252 passed / 29 skipped / 323 subtests**（新增 3 条：限深收全量、深度窗口仍生效、`find_one` 未被带偏） |
| `pyflakes spycore` | 干净 |
| `bench/api_tour.py` | 104 项，FAIL 0 |
| 发布树 `D:\spycore` | 227 passed，版本守卫通过 |
| 干净 venv `venv-spycore-0216` | 真机冒烟 **19/19 PASS** |

轮子：`spycore-0.2.16-py3-none-any.whl`，**137,483 B**，
SHA256 `53BC9DAFF0F1AF935D65F96954271B8F666E1A17E2714659903D397F74EF7899`。

## 升级建议

- 用 `searchDepth` 做「找全部」的：升级后条数会变多（这是修复，不是回归）。按 `foundIndex`
  取第 N 个、做单点验证的路径不受影响。
- 依赖旧行为（限深只回 1 条）写判定的代码：几乎没有，因为那与「find_all」的名字相反。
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
