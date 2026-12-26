# -*- coding: utf-8 -*-
"""建 0.2.18 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0218.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.18'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.18-py3-none-any.whl'

BODY = """只动文档与基准件，运行时零改动。这一版主要交付一件东西：**把「常用读取类 API
是否比老包快」这件事，从「说法」变成可复跑的双栈同进程数字。**

## 1. 基准扩表：4 项 → 10 项

此前 `bench/api_ab_sameproc.py` 只覆盖探针类（`find_top_window`、`element_from_point`、
`element_from_handle`、`element_from_cursor`），常用读取类一直是空白。本版把它们
纳入同一进程、同一交替口径：

| 项 | 老包对等件 | spycore |
|---|---|---|
| `kids` | `GetChildren()` | `children()` |
| `kids16` | 子级批量取 16 属性 | `children(cached=True)` |
| `prop_name` | `Control.Name` | `prop('name')` |
| `prop_rect` | `Control.BoundingRectangle` | `prop('rect')` |
| `find_name` | 真搜同名子级 | `find_child(name=...)` |

两项栈在**同一进程内交替跑**，避免跨进程噪声与 provider 地板差异被算进结论。

## 2. 修掉一个测量口径错误（285× → 1.03×）

初版把老包 `Control(Name='...')` 当作「按名字搜索」计时，得出了 285× 的差距。
实际它只构造一个**惰性对象**，当场不搜索，1.3 µs 就返回；真正搜索发生在后续
属性访问里。改成两边都逼到真搜之后，实测 **1.03×**——即持平。

这个错误比数字本身重要：它说明「拿对方构造器比自己的搜索函数」这种口径
会凭空造出上百倍优势。README 因此新增两节：

- 「0.2.18 起：常用读取类也进同一张表」——把 10 项结果列成表，标明
  **单次调用 1.0 上下就是上限**，差距只可能来自批量路径（整树取属性 / 缓存）。
- 「测量陷阱：老包的 `Control(Name=)` 当场不搜索」——把上面这个过程和
  1.3 µs / 285× / 1.03× 三个数字都写进去，供他人复核时避开同一个坑。

## 门禁

| 项 | 结果 |
|---|---|
| `pytest tests` | **1264 passed / 29 skipped / 323 subtests**（本版无运行时改动，用例数不变） |
| `pyflakes spycore` | 干净 |
| 发布树 `D:\spycore` | 239 passed，版本守卫报「版本一致：version = 0.2.18」 |
| 干净 venv 冒烟 | 14/14 PASS（`venv-spycore-0218` 装轮子后跑 `smoke_0214.py`） |
| 轮子 | 140,497 B / `D4A6F5CB47470E52E9A52ACC594C725A7B3B6DFA32511C3F7BB2900BBB8B9737` |

## 怎么复跑

```
D:\DoubaoOut\venv-ab2\Scripts\python.exe D:\ControlCatcher\bench\api_ab_sameproc.py `
    --title 资源监视器 --iters 30 --rounds 3 --out D:\DoubaoOut\ab_sameproc.json
```

末行写 JSON（`kind=sameproc`），每项给出新栈 / 老包的中位与比值。**跑之前先确认空载**，
两个 AI 同时跑会把同一次调用拖慢 3 倍。

## 结论口径（请按这个读表）

- 单次读取类：**1.0 上下就是上限**，老包已经贴着 provider 地板，`0.95×`~`1.14×`
  都属于跨进程噪声，不要拿来当卖点。
- 真正的差距在**批量路径**（大窗口整树取属性）与**动作层**（老包动作后
  `waitTime=0.5` 硬睡、`Click()` 内写死 `sleep(0.05)`）。
- 对第三方 RPA（如 FlowSo）而言，若它已把 `waitTime` 设 0，换库只剩零点几毫秒级
  收益；换库理由应转为许可、体积、行为可预测、两个产品共用一层。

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