# -*- coding: utf-8 -*-
"""建 1.1.0 的 Release 并上传轮子 + sdist（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_110.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v1.1.0'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
ASSETS = [
    r'D:\ControlCatcher\dist_pkg\spycore-1.1.0-py3-none-any.whl',
    r'D:\ControlCatcher\dist_sdist\spycore-1.1.0.tar.gz',
]

BODY = """## 1.1.0 — 给「点了之后那一下」可选地验一下

公开面**只加不改不删**（29 模块 / 235 → **241** 名字），1.0.0 的每一行行为逐字保留：
新能力全部走**默认值不变**的可选参数。三件事都不是拍脑袋，来自另一个产品在这套库上
实测暴露的真空 —— 「单击零等待」那一档根本不判控件死活，`Invoke` 拿到 pattern 就发；
批量时每节点 16 项属性各来一次跨进程往返。

### ① 三档动作校验 `verify=`

| 档位 | 校验什么 | 代价（缓存树元素常态） | 适合 |
|---|---|---|---|
| `'none'`（默认） | 什么都不验，拿到 pattern 就发 | 基线 0.697 ms | 批量脚本、确信界面没动 |
| `'alive'` | 动作**前**判窗口句柄还在 | **+0.013 ms** | 想挡住「窗口已经没了」 |
| `'identity'` | 动作前取身份指纹、动作**后**再读一次比对 | **+0.079 ms**（+11%） | 人手动一两下、必须知道「点到的是不是同一个」 |

`alive` 只判窗口在不在，**控件被重建会放行**；`identity` 在这种情况下抛 `UiaStale`（带「重建」），
调用侧可据此重新定位。实时元素（`cached=False`）上 `identity` 是 +0.669 ms（+92%），
最坏情形已写明。实测脚本 `bench/verify_tiers.py`：每档 300 次、**每轮随机打乱顺序**、
同轮配对取差值（固定顺序会量出 `alive +0.232 ms` 的假象，改随机后消失）。

### ② 建树/查找按字段裁缓存 `fields=`

`props.IDENTITY_FIELD_KEYS` 是身份五项。`fields=None` 取的就是 1.0.0 那两份固定请求本身，
行为逐字一致；给了字段集才按它构造，同字段集共用一个实例。未知属性名抛 `ValueError`
并点出名字，空集抛 `ValueError`，裸字符串抛 `TypeError`。

### ③ Win32 捷径与对账

`quick.win32_rect / win32_class_name / win32_process_id / rect_cross_check`：UIA 仍是权威，
不一致记 `diag` 的 `win32.rect_mismatch` 并照旧返回 UIA 的值；句柄读不到记 `win32.hwnd_unreadable`。

### ④ 事件增量样例

`bench/event_recipes.py`：`child_added` / `child_removed` / `property_changed` 三段，全带兜底重枚举。
这一版实测给了硬答案：WinForms 走 MSAA 桥，**三种变化一条事件都不来**（0/0/0），
只能靠兜底——重枚举一个支 9.07~12.86 ms。样例写法是「来增量、没来重枚举」，不假设事件一定来。

### 验收

| 项 | 结果 |
|---|---|
| 源码树全量门禁 | **1620 passed / 30 skipped / 414 subtests**（pyflakes OK、死属性 0 处） |
| 发布树（本仓库） | **571 passed / 83 subtests**（先起两个靶窗） |
| `twine check`（轮子 / sdist） | 均 **PASSED** |
| 干净 venv 从 sdist 装 → 冒烟 | **47 项全过** |
| 公开面 | 29 模块 / 241 名字（1.0.0 的 235 个一个没动） |

### 本版顺手修掉的自身缺陷

`find_all(cached=False)` 一度会白取一次缓存请求，让 10 条既有 `depth` 用例（替身不实现
缓存请求）直接红；改成只在 `cached=True` 时取，非缓存路径回到 1.0.0 行为。

### 已知未了

- PyPI 无 token，分发只走 GitHub Release；CI 因 PAT 缺 `workflow` 作用域推不上去。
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
