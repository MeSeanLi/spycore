# -*- coding: utf-8 -*-
"""建 0.2.9 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_029.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.9'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.9-py3-none-any.whl'

BODY = """堵掉 `find_all` 里同一类假绿的第二条通道，并把派生物收进仓库。

## 改了什么

1. **NULL 的第二种形态也纳入重试。** 0.2.8 只处理了「provider 回一个值为 NULL 的数组指针」；
   但 comtypes 还会在访问时抛 `ValueError: NULL COM pointer access`，那条分支当时仍 `return []`。
   语义上这是同一件事（provider 没给结果 ≠ 没命中），当成空列表就是假绿。
   - 现在两种形态都算一次 NULL 尝试：20/40 ms 退避，第 3 次仍是 NULL 才抛 `UiaError`；
   - 「真的没命中」provider 回的是**有效空数组**（`Length=0`）：只问一次、不重试、不睡，返回 `[]`。
2. **`bench/live_cache_check.py` 入库。** 0.2.8 的 README 声称新增了它，但它不在 tag `v0.2.8` 树里
   （同步清单只带了 `bench_ab.py`、`api_ab.py`）。现在 `bench/` 下 `live_cache_check.py`、
   `api_tour.py`、`api_ab.py`、`bench_ab.py` 四个脚本都在仓库里，能对着装好的包独立复跑。
3. **文档口径更正。** 0.2.7 的旧行为是**抛裸** `ValueError`，不是回 `[]`；README 与 `find_all`
   docstring 都按实测重写。

## 真机证据

- 门禁：`1172 passed, 29 skipped, 323 subtests passed`（pyflakes + 死属性门禁 + 全量回归）
- 公开 API 巡游 `bench/api_tour.py`：93 项 **FAIL 0**
- `bench/live_cache_check.py`：8 项 **ALL PASS**
- 资源监视器两条路复验：`find_all(Descendants, name='绝不存在的名字')` → `[]`（4.5 s，有效空数组）；
  `find_all(Descendants)` → 5,398 条（3.8 s，同一台机器同一时刻）
- 新增 3 条单测 + 改写 1 条（`test_find_all_null_becomes_empty` 固化的正是「NULL 当空」，已改为
  `test_find_all_null_is_not_empty`）

## 兼容性

无 API 变更。行为差异只有一处：以前「NULL → `[]`」的路径现在会重试，仍失败则抛 `UiaError`
而不是静默返回空列表。要靠 `find_all` 判「控件不存在」的调用方，请把 `UiaError` 当成
「provider 暂时答不出」处理，而不是「不存在」。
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