# -*- coding: utf-8 -*-
"""建 0.2.8 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_028.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.8'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.8-py3-none-any.whl'

BODY = """把 access 层最后一类「假绿」堵掉：**provider 回 NULL 数组 ≠ 没命中**。

## 改了什么

1. `find_all` 不再把「值为 NULL 的数组指针」当成空列表。资源监视器
   `FindAll(Descendants, true_condition)` 实测会：一次给 NULL、隔一会儿再问给回几千上万条，
   偶尔连 NULL 两次。旧行为会把它返回成 `[]` —— 明明命中了却报 0 条，下游据此判「控件不存在」，
   是彻底的假绿。
   - 现在：带 20/40 ms 短退避**重试到第 3 次**；三次都 NULL 才抛 `UiaError`，
     消息里写明「NULL 不是空结果」，由调用方决定换策略。
2. 新增 `bench/live_cache_check.py`：真机逐条验「活值不会被缓存」——
   `root_element()` 复用同一对象 / 展开状态改后仍读新值 / `SetValue` 后 `text()` 读新值 /
   `clear_patterns()` 后仍可读 / 不支持的 Pattern 连两次都给 `None`，末行 `ALL PASS` 才算过。

## 真机证据

- 门禁：`1168 passed, 29 skipped, 323 subtests passed`（pyflakes + 死属性门禁 + 全量回归）
- 公开 API 巡游 `bench/api_tour.py`：93 项 **FAIL 0**
- `bench/live_cache_check.py`：7 项 **ALL PASS**
- 新增 3 条单测（NULL 一次后拿到结果 / 连 NULL 两次后拿到结果 / 三次 NULL 抛 `UiaError`）

## 兼容性

纯修 bug，没有 API 变更。唯一行为差异：以前「NULL 数组 → `[]`」的路径现在会重试，
仍失败则抛 `UiaError` 而不是静默返回空列表。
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
    'tag_name': TAG, **target, 'name': 'spycore 0.2.8',
    'body': BODY, 'draft': False, 'prerelease': False})
print('release id =', rel['id'], rel['html_url'])

with open(WHEEL, 'rb') as fh:
    blob = fh.read()
asset = call('POST',
             f'https://uploads.github.com/repos/{REPO}/releases/{rel["id"]}/assets?name=spycore-0.2.8-py3-none-any.whl',
             headers={'Content-Type': 'application/octet-stream'}, raw=blob)
print('asset =', asset['name'], asset['size'], 'state', asset['state'])
print('download =', asset['browser_download_url'])
