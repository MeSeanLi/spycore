# -*- coding: utf-8 -*-
"""建 0.2.10 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0210.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.10'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.10-py3-none-any.whl'

BODY = """把 `find_all` 的 NULL 承诺补齐到「结果消费段」，并把失败路径的诊断做对。

## 改了什么

1. **结果消费段纳入保护（S-2）。** 0.2.9 只保护了「拿到数组」这一步；`found.Length` / `GetElement(i)`
   仍在重试循环之外。一个「truthy 但坏掉」的数组会让裸 `ValueError('NULL COM pointer access')`
   直接漏给调用方、且只问 1 次。现在整段在 `try` 里，NULL 一律算一次尝试（与「回 NULL 数组」
   「调用时抛 NULL」同口径），第 3 次仍 NULL 才抛 `UiaError`。
2. **失败路径诊断（S-3）。** 三次 NULL 的 `UiaError` 以前 `__cause__` 是 `None`，现在带上最后一次
   原始异常；文案区分「只**回** NULL 数组」与「只**抛** NULL COM pointer access」；NULL 判据从宽泛
   子串 `'NULL COM pointer' in str(exc)` 收紧为 comtypes 那条固定消息前缀匹配——
   `'upstream said: NULL COM pointer is deprecated'` 不再被白重试三趟（1 次就转 `UiaError`，保留 cause）。
3. **`find_first` 的不对称写进文档（S-1）。** `FindFirst` 未命中在 WinForms 上本来就回 NULL，无法与
   「瞬时 NULL」区分；对它重试会让所有正常的否定查找多问两趟。所以 `find_first` 保持一发式、
   NULL → `None`，并在 README 新增「`find_first` 的 `None` 有两种来源」一节，明确「要区分确实不存在
   和 provider 状态不稳，用 `find_all` 判空」。
4. **`spycore.__version__`。** 走 `importlib.metadata`（源码树 fallback `0.0.0+source`）；顺带把
   `__init__` 里「GlobalControlSpy 的 COM 边界层」的旧自我介绍改成 UI Automation 层的说法。

## 真机证据

- 门禁：`1177 passed, 29 skipped, 323 subtests passed`（pyflakes + 死属性门禁 + 全量回归）
- 公开 API 巡游 `bench/api_tour.py`：93 项 **FAIL 0**
- `bench/live_cache_check.py`：8 项 **ALL PASS**
- 新增 5 条单测：坏数组读 `Length` 抛 NULL → 3 次尝试 + `UiaError(cause=ValueError)`；`GetElement` 抛 NULL
  → 同样；三次 NULL 保留 `__cause__` 且文案含「抛」；`is_null_pointer` 不再子串匹配；非 NULL 的
  `ValueError` 1 次即转 `UiaError`

## 兼容性

无 API 变更（只多了一个模块级 `__version__`）。行为差异：坏数组形态不再漏裸 `ValueError`；三次 NULL 的
`UiaError` 现在带 `__cause__`；非 comtypes 的、恰好含 `NULL COM pointer` 字样的 `ValueError` 不再被重试。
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