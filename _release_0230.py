# -*- coding: utf-8 -*-
"""建 0.2.30 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\Python314\\python.exe D:\\spycore\\_release_0230.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.30'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.30-py3-none-any.whl'

BODY = """## 0.2.30 — 批量读属性一次带回，外加两个真机踩出来的坑

主题：**「把这一层控件都列出来，看每个是什么」不要再逐项跨进程**。这是 RPA 里最常见的
形状，老包只能 `1 + N + 7N` 次调用；spycore 现在能压到 1 次。

### 1. `children(cached=True)` / `find_all(cached=True)`

`FindAllBuildCache` 一次调用把每个子级的 16 项属性一起带回来，随后 `name` / `rect` /
`automation_id` 读元素自带缓存，**零跨进程**。

同机、同进程、**交错各 10 轮取中位数**（`bench/batch_props_ab.py`）——顺序测量会把
冷启动算到先跑的那条路上，0.2.29 之后的几次误判都是这么来的：

| 场景 | 逐项实时 | 一次带回 | 比值 |
| --- | --- | --- | --- |
| 21 个子级 × 7 属性（bulk 靶窗） | 236~283 ms | 186~238 ms | **0.79~0.84×** |
| 5 个子级 × 7 属性（action 靶窗） | 77~82 ms | 74~78 ms | 0.96× |

子级越多、属性读得越多越值；一两个子级基本持平（缓存请求本身要算一次）。

### 2. `quick.root_children(cached=True)`

桌面名册也能一次带回属性。**本机数字不稳定**（同一脚本连跑，默认路 110~524 ms、
缓存路 122~231 ms，机器上同时有别的东西在跑），所以这里不写倍速，只给可复跑口径
`bench/root_roster_ab.py`；口径由 `test_roster_cached_live.py` 守着（窗口数、顺序、
name/automation_id 必须与默认路完全一致）。

### 3. 一条反例，写下来免得以后又吹

`find_first(cached=True)` 顺手读 7 个属性：顺序测量显示 0.85×（快 15%），改成交错测量
后是 0.92~1.19×。**单个元素 + 少量属性，缓存路没有稳定优势**，别给单点查找加
`cached=True`。

### 4. 桌面根会整体失效：重取一次，不静默降级

干净 venv 真机冒烟踩到：窗口正在创建/销毁的那一瞬，`root_children(cached=True)` 抛
`UiaStale`（0x80040201）。库里清掉进程内缓存的桌面根、**重取一次再试一次**；仍失败
就往外抛。**不静默降级成实时路**——否则你以为走了缓存，其实每次都在逐项跨进程。
`test_root_children_retry.py` 四条离线用例钉住语义（重试一次 / 第二次仍失效则抛 /
实时路不重试 / `cached=False` 原样透传）。

### 5. 事件注册冷启动：默认上限 10 s → 30 s

同一进程里**第一次** `bus.listen(...)` 要现场生成 comtypes 类型库，机器被重活抢满时会
跑到 10 s 以上（真机见过 4744 ms 才注册成功），被 10 s 默认值误报成「事件线程挂了」；
同进程第二次只要 6~12 ms。`EventBus(ready_timeout=30)` / `listen(timeout=30)` /
`_submit(timeout=30)` 都放宽到 30 s，docstring 写明「这是注册等待，不是等事件」，
仍然超时照旧抛，不吞。

### 门禁

- 源码树：**1507 passed / 28 skipped / 326 subtests**（收集 1535 条，+7 条新用例）
- 发布树（同步后独立跑）：**460 passed**
- `pyflakes spycore`：干净
- 干净 venv 装轮子冒烟：**7/7**（版本、能力导入、按钮矩形、按图找回 18 ms、
  焦点事件、桌面名册两路口径一致 33 个窗口、读路径 5.7 ms）

Apache-2.0。轮子零第三方依赖，只需要 `comtypes`。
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
# release asset 上传必须用响应里的 upload_url（uploads.github.com）；走 api.github.com 会 404。
asset = call('POST',
             rel['upload_url'].split('{')[0] + f'?name={name}',
             headers={'Content-Type': 'application/octet-stream'}, raw=blob)
print('asset id', asset['id'], asset['size'], 'B')
print('done', TAG)
