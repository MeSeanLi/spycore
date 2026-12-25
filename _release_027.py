# -*- coding: utf-8 -*-
"""建 0.2.7 的 Release 并上传轮子（GitHub REST API）。"""
import json
import os
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.7'
COMMIT = '05b2f4bfed76eaf340d55013e28a1b55b94c7ef6'
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.7-py3-none-any.whl'

BODY = """按「常用 API 逐个对表」逐项优化，赢的地方全部落在**少跑一趟 COM**。

## 改了什么

1. `quick.root_element()` 按 Runtime 缓存桌面根 —— `GetRootElement` 0.066 ms → **0.0003 ms**
2. `Element.pattern()` 缓存 `(PatternId, typed, interface)` → Pattern 对象，**「不支持」也缓存**
   （记事本 `Edit` 对 TextPattern 每次必败，不该每次都去撞）—— `GetCurrentPattern` 0.137 ms → **0.0004 ms**
   - 控件真的换了能力时调新增的 `Element.clear_patterns()`
3. 由此「读状态」从 2 趟跨进程往返降为 1 趟（目标：资源监视器，同一控件反复读）：

| 场景 | 0.2.6（=老包写法） | 0.2.7 | 老包 uiautomation 2.0.29 |
|---|---|---|---|
| 读展开状态 ExpandCollapse | 0.251 ms | **0.097 ms** | 0.251 ms |
| 读滚动位置 Scroll | 0.413 ms | **0.208 ms** | 0.413 ms |
| 读勾选状态 Toggle | 0.630 ms | **0.262 ms** | 0.630 ms |
| `text()`（记事本 Edit） | 0.342 ms | **0.264 ms** | 0.342 ms |

4. 仓库收进 `bench/api_ab.py`（17 个常用 API 的同口径 A/B，两栈独立进程、3 轮中位），README 补逐 API 对表与「哪里注定追不上」的结论。

## 仍然追不上的地方（明说）

单属性实时读是 **provider 地板**（本机 `raw.CurrentName` 就是 0.12 ms 量级），老包 0.129 / 我们 0.132，差值在噪声内。想快只有「不要实时读」——用 `find_all(cached=True)` 或 `build_tree` 的缓存元素。

## 真机证据

- 门禁：`1165 passed, 29 skipped, 323 subtests passed`（pyflakes + 死属性门禁 + 全量回归）
- 公开 API 巡游 `bench/api_tour.py`：93 项 **FAIL 0**
- 整树（含逐节点读属性）：**5.18 s / 4620 节点**，老包 8.05 s / 4590 节点（每节点 1120 µs vs 1753 µs）
- 轮子 `spycore-0.2.7-py3-none-any.whl`，112,876 B，
  SHA256 `A7FBC107584F7D1D1F710BF6F7B1F7A36543FB05E9EA9DBFFB748761A187B4A9`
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


rel = call('POST', f'https://api.github.com/repos/{REPO}/releases', {
    'tag_name': TAG, 'target_commitish': COMMIT, 'name': f'spycore 0.2.7',
    'body': BODY, 'draft': False, 'prerelease': False})
print('release id =', rel['id'], rel['html_url'])

with open(WHEEL, 'rb') as fh:
    blob = fh.read()
asset = call('POST',
             f'https://uploads.github.com/repos/{REPO}/releases/{rel["id"]}/assets?name=spycore-0.2.7-py3-none-any.whl',
             headers={'Content-Type': 'application/octet-stream'}, raw=blob)
print('asset =', asset['name'], asset['size'], 'state', asset['state'])
print('download =', asset['browser_download_url'])
