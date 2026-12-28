# -*- coding: utf-8 -*-
"""建 0.4.0 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_040.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.4.0'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.4.0-py3-none-any.whl'

BODY = """## 0.4.0 — 性能兑现：把「不弱于老包」变成两档可复跑的全项表

这一版不加新能力，只交一件事：**库级性能门槛，逐项有数、可复跑、两档一致。**
另外把多屏混合缩放的判据补成可测的显式规则。

### 口径先说清：这台机器测不出「空载」

本机常年多 AI 会话并存，20 次采样的忙率中位 55.5%，空载做不到。所以门槛改成
**同一窗口内的比值**，跑两档：

- 背景档：忙率中位 58%
- 带载档：三个忙循环打满，忙率中位 100%

工具 `bench/api_ab_sameproc.py`，**同一个进程**里两栈逐次交替，15 轮 × 40 次，
每轮翻转先后顺序，取中位数。目标窗口：资源监视器（≈5500 节点）。

### 10 项全表（两档一致：领先 2、持平 8、落后 0）

| 项 | 背景档 new/old | 比值 | 带载档 new/old | 比值 |
|---|---|---|---|---|
| `from_point` | 2.844 / 2.938 ms | 0.97× | 1.755 / 1.827 ms | 0.96× |
| `focused` | 1.199 / 1.433 ms | **0.84×** | 0.920 / 1.100 ms | **0.84×** |
| `clickable` | 7.188 / 7.198 ms | 1.00× | 5.374 / 5.351 ms | 1.00× |
| `same` | 0.188 / 0.183 ms | 1.02× | 0.189 / 0.183 ms | 1.03× |
| `children` | 4.686 / 4.635 ms | 1.01× | 3.182 / 3.052 ms | 1.04× |
| `children16` | 5.653 / 7.261 ms | **0.78×** | 3.960 / 5.357 ms | **0.74×** |
| `rect` | 0.131 / 0.129 ms | 1.01× | 0.110 / 0.109 ms | 1.01× |
| `name` | 0.148 / 0.144 ms | 1.03× | 0.116 / 0.115 ms | 1.01× |
| `control_type` | 0.140 / 0.137 ms | 1.02× | 0.113 / 0.110 ms | 1.03× |
| `find_first_name` | 3.219 / 3.192 ms | 1.01× | 2.173 / 2.215 ms | 0.98× |

绝对值不当基线（机器负载会变），**只看比值**；两档比值高度一致，说明结论抗负载。

### 修掉唯一真落后过的 `rect`：1.10× → 1.01×

三处成本，逐条削：

1. `ctypes` 的 `argtypes`/`restype` 从「每次调用重设」改成 import 时配一次；
2. 「本线程是否已 per-monitor v2」按线程缓存（`_TLS.aware`，由 `pin`/`restore`/`refresh` 维护）；
3. **全屏 96 DPI 快路**：所有显示器都是 96 时系统根本不虚拟化坐标，钉上下文纯属
   白花钱。改走一次浮点比较，实测快路开销 0.17~0.20 µs/次，首次扫描 134 µs。

### 多屏混合缩放：判断基准是「所有显示器」，不是主屏

一块 100%、一块 125% 是最容易被忽略的场景：

- 新增公开 `screen.monitor_dpis()`，直接报每块屏有效 DPI（如 `[96, 120]`）；
- **只要有一块不是 96，快路立刻关闭**，坐标必须先钉 per-monitor v2 再读，
  这样 125% 屏上的 `BoundingRectangle` 不会被虚拟化成逻辑坐标；
- 钉上下文是**每线程一次**，稳态开销和全 96 相同（一次时间比较）；
- `refresh_thread_dpi_state()` 现在**同时清缩放缓存**，改完缩放立刻生效；
  TTL 由 5 s 收到 2 s；
- 判不出来（Win7 无 `shcore`、一块屏都问不到）保守返回「不是全 96」——宁慢不错。

门禁用注入把它钉住（`tests/test_dpi_fastpath.py` 7 → 11 条）：`[96,120]` 必须关快路
并在 UNAWARE 线程上真的钉住、空 DPI 表必须保守关快路、`refresh` 必须清缩放缓存、
已感知线程不得重复 pin、`rect` 必须与裸读 `CurrentBoundingRectangle` 完全一致。

### 动作层同口径复测（老包一律关 `waitTime`）

`Invoke` 0.66×、`Invoke→计数+1` 0.69×、`Invoke（间隔100ms）` 0.84×、`Toggle→翻转`
0.65×、`SetValue→读回` 0.65×、`Toggle 后读` 0.68×；鼠标点击 **0.522 ms vs 681 ms**。
同一批在忙率 100% 下复跑仍是亚毫秒（0.36~0.69 ms），**不是空载假象**。

### 门禁与公开面

- 源码树：**1559 passed / 28 skipped / 332 subtests**（0.3.1 是 1549）
- 发布树独立跑：**508 passed / 3 subtests**
- `pyflakes` 干净；死属性门禁命中 0 处；靶窗自举 + 收尾都在门禁里
- 干净 venv 只装轮子冒烟：**18/18 全过**（新增 4 条：`monitor_dpis` 报每块屏 DPI、
  本机全 96 走快路、注入 `[96,120]` 关快路、空表保守关快路）
- 公开面：28 个模块 / **229** 个名字（加 `screen.monitor_dpis`，并补记此前漏记的
  `screen.refresh_thread_dpi_state`）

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
