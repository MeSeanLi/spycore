# -*- coding: utf-8 -*-
"""建 0.2.22 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0222.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.22'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.22-py3-none-any.whl'

BODY = """## 0.2.22 — 补「普通使用者最先撞上」的三组缺口：超时轮询查找 / 导航三兄弟 / 11 个额外属性

来源：第三方独立复核（2026-12-26，0 阻断 / 0 严重 / 4 建议）里建议-3 的缺口清单，按「普通使用者
碰到的概率」排序取前四条。三组都是**新增**，老调用零改动。

### 1. 带超时轮询的查找：`wait.find_first` / `wait.window`

老包有 `control.Exists(maxSearchSeconds, searchIntervalSeconds)`；我们此前只有「等一个**已经拿到的**
元素」的 `wait_exists`，想等「还没出现的控件」得自己 `while True: sleep()`。

```python
edit = wait.find_first(dlg, 3.0, automation_id='EDT')      # 命中返回元素本身
dlg  = wait.window('另存为', 3.0, 0.2)                      # 等新窗口弹出
```

- **命中返回元素**，不是 True —— 不用再按同一串条件回头找一次（那时界面可能已经变了）。
- 条件原样转发（`name` / `class_name` / `automation_id` / `control_type`）；`depth` / `scope`
  **显式给才转发**，不改写 `find_first` 的默认语义。
- 超时消息带条件与**轮询次数**：`等待控件出现（name='就绪'）超时：实际等 3.002s（预算 3s）/ 轮询 61 次未成立`。

**`wait.window` 的代价不对称，这条必须说清**（实测）：`FindWindowW` 找得到句柄时一次 1~2 ms；
**找不到时**要退去枚举整个桌面顶层窗口，同一函数本机实测 **85 ms ~ 1.7 s**（随桌面窗口数与负载起伏，
跨运行差 20×）。所以 `interval` 别设 0.05，给 0.2~0.5。

### 2. 导航三兄弟：`last_child()` / `next_sibling()` / `previous_sibling()`

老包有 `GetLastChildControl` / `GetNextSiblingControl` / `GetPreviousSiblingControl`，我们只有
`first_child()` / `parent()`。都走 **raw 视图** walker、都只问一个、NULL 指针一律当「没有」。

**实测过、如实说**（批量靶 21 个直接子级，本机 WinForms）：

| 做法 | 中位 |
|---|---|
| `next_sibling()` 走一步 | **1.4 ms** |
| `children()[1]` 整批再取 | 33.0 ms |
| `last_child()` 走一步 | **100.5 ms** |
| `children()[-1]` 整批再取 | **33.2 ms** |

兄弟导航快 **24×**；末子导航反而慢 **3×** —— WinForms 的 provider 在 `GetLastChildElement` 内部
正是把子级枚举了一遍，还多付一次代理映射。`last_child()` 留着是为了**语义完整**，不是为了快；
只要末子请仍用 `children()[-1]`。这条写进了 docstring 与 MIGRATION，免得后来人当优化用。

### 3. 11 个常用但此前没暴露的属性

`is_password` / `is_content_element` / `is_data_valid_for_form` / `is_required_for_form` /
`item_status` / `item_type` / `orientation` / `culture` / `provider_description` /
`aria_role` / `aria_properties`。

- **不进那 16 项缓存请求**：那 16 项是缓存请求、基准、测试的共同前提，改要评审；而且实测多加一项
  缓存属性会按节点数线性变贵（`localized_control_type` 在 5400 节点上单项 +1295 ms）。
  这 11 项按需现取，本机实测**单项 0.10~0.15 ms**。
- 读不到（NULL 指针）返回**安全空值**而不是抛：`is_data_valid_for_form` 读不到按 `True`（不冤判），
  文本给 `''`，枚举给 `0`。
- `is_password`：**自动化第一步就该问它**，否则读出来的值会被原样写进日志/报告。

### 门禁与冒烟

- `pytest tests`：**1340 passed / 29 skipped / 323 subtests passed**（0.2.21 是 1309，本轮 +31）
  新增 `tests/test_wait_search_nav.py` 20 条、`tests/test_nav_props_live.py` 11 条
- `pyflakes spycore` 干净
- 发布树独立跑：**295 passed**（0.2.21 是 264）
- 真机核对：`test_nav_props_live.py` 11 条在批量靶（426 元素）上全绿，
  `last_child() == children()[-1]`、`next_sibling() == children()[1]` 用 `same()` 交叉验证
- 干净 venv（`venv-spycore-0222`）装轮子冒烟 **14/13 PASS**，另跑 `smoke_0222_new_api.py`：
  `wait.window` 拿到真实窗口、导航取到真实邻居、11 个属性读出真实值、超时消息格式正确
- 轮子 152,692 B，包内无 `*.egg-info`（构建后已删）

安装：`pip install spycore-0.2.22-py3-none-any.whl`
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