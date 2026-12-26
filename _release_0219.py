# -*- coding: utf-8 -*-
"""建 0.2.19 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0219.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.19'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.19-py3-none-any.whl'

BODY = """## 0.2.19 — 导入瘦身 + 窗口定位快路

两处**运行时**改动，都砍在“每个脚本都要付一次”的固定成本上。

### 1. import 不再为读一个版本号拉起 `importlib.metadata`

- 改前实测 `import spycore.uiapp.quick`：**806.7 ms**，其中 `importlib.metadata`
  **360.9 ms**、`comtypes._post_coinit._adapters` 107.9 ms。
- `__version__` 改为 PEP 562 懒加载（`__getattr__` + `__dir__`）：`import spycore` 之后
  `importlib.metadata` 不在 `sys.modules`，只有真去读 `spycore.__version__` 才付那一次。
- 与 `uiautomation 2.0.29` 交替采样 10 轮：**中位 1.07×，最小 0.97×**（改前同口径曾测到 1.46× 慢）。

### 2. `quick.window()` / `quick.find_top_window()` 走 Win32 句柄快路

先 `FindWindowW(None, title)` 拿句柄，再 `ElementFromHandle` 一次；句柄拿不到、或拿到元素的
`name` 与要求的标题不等，才退回 `FindFirst(Children)` 慢路。`cached=True` 不吃快路（保原语义）。

- `quick.window("资源监视器")`：**27.4 ms → 1.27 ms**
- `quick.find_top_window(...)`：**46.9 ms → 1.96 ms**

### 3. 新增场景级基准：`bench/scenarios.py` + `bench/bulk_target.ps1`

单次 API 已证持平，真实脚本是串起来的，于是按场景量（同进程交替采样，判级写死
≤0.95 我们快 / ≥1.05 我们慢 / 中间持平）：

| 场景 | new/old | 判级 |
|---|---|---|
| `probe_window` 按标题拿窗口+读身份 | 0.08×~0.37× | 我们快 |
| `read_kids` 读全部直接子级 name | 0.97×~1.11× | 持平 |
| `find_name` 按名字找按钮 | 0.88×~1.13× | 持平 |
| `click_invoke` Invoke 点击 | 0.93×~0.94× | 我们快 |
| `click_physical` 物理点击 | 0.19×~0.22× | 我们快 |
| `set_edit` 找输入框 + SetValue | 0.03× | 我们快 |
| `bulk_live` 426 元素逐读 | 1.00× | 持平 |
| `bulk_cached` 426 元素走缓存档 | 1.02× | 持平 |

三条结论：
1. 动作层与窗口定位是真领先（物理点击 4~5×、SetValue 30×、拿窗口 3~12×），差在设计：我们不夹睡眠、不进桌面搜索。
2. 读取类就是持平，贴着 provider 地板，别再指望这里出数字。
3. **自我否定**：`descendants(cached=True)` 在 WinForms 批量靶上 1759 ms，逐读 1657 ms —
   缓存档并不更快。“一次 FindAll 带 16 属性就一定更快”是错的，已从卖点里删掉。

### 4. 门禁与真机冒烟

- `pytest tests`：**1280 passed / 29 skipped / 323 subtests passed**
- `pyflakes spycore`：干净
- 新增单测 14 条：`tests/test_import_cost.py` 6 条（子进程验证 import 不拉 metadata）、
  `tests/test_window_fastpath.py` 8 条（快路命中 + 三条退回条件 + 2 条真机集成）
- 干净 venv 装轮子冒烟：**14/13 PASS**（资源监视器真机）
- 轮子 143,665 B

### 5. 口径说明（别把这些数字当空载值）

这批数字在与第三方独立复核**并行**（CPU 82~100%）的机器上采：比值为交替采样（两栈同受干扰），
绝对值只能当上界看。**空载复测列为 0.2.20 第一件事。**

安装：`pip install spycore-0.2.19-py3-none-any.whl`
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