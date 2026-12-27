# -*- coding: utf-8 -*-
"""建 0.3.0 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_030.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.3.0'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.3.0-py3-none-any.whl'

BODY = """## 0.3.0 — 公开面冻结（1.0 第一条门槛）

以前「什么算公开 API」是隐式的：有的模块有 `__all__`、有的没有，外面能用什么靠
`dir()` 猜。这一版把表面**写下来并上锁**。

### 1. 13 个公开模块全部有显式 `__all__`，共 **149 个公开名字**

只算模块自己定义的名字，不把 import 进来的名字算成对外表面（`element` / `quick` /
`wait` / `window` 之前一个 `__all__` 都没有）。`capture` 里的 ctypes 结构体属实现
细节，不进公开面。

### 2. 两份生成物 + 一条门禁

- `pkg/api_surface.txt`：机器比对用的快照
- `pkg/API.md`：人读版清单（同源生成，别手改）
- `tests/test_api_surface.py`：现算 vs 快照逐字节比对，不一致就红并打印 diff

**自证过一次**：临时从 `capture.__all__` 删掉 `save_bmp`，门禁立刻红并输出
`- save_bmp function 存成 BMP，返回写入字节数。`；还原后三条用例全过。

### 3. 「每个公开 API 有文档」变成机械检查

补齐 4 个缺说明的公开函数（`input.send_vk`、`window.minimize` / `maximize` /
`is_minimized`）与 2 个模块级导出函数；任何公开名字缺 docstring 首行，门禁直接红。

### 4. README 新增「兼容性与弃用」

版本位语义（PATCH/MINOR/MAJOR 各管什么）、弃用三步流程（先标记 + 至少保留两个
小版本 + 到期再删并写替代品）、什么算破坏性变更（删名字、改必选参数、改默认值、
改返回形状、改异常类型、改坐标口径、把「不抛」改「抛」……）。

### 门禁

- 源码树：**1548 passed / 30 skipped / 331 subtests**
- 发布树独立跑：**499 passed / 3 subtests**（本轮把 `test_api_surface.py` 与
  `test_rect_win32_live.py` 加进同步清单，之前它们是「发布树里根本没跑」）
- `pyflakes` 干净；死属性门禁命中 0 处
- 干净 venv 只装轮子冒烟：**14/14 全过**（新增一条：轮子里 13 个公开模块都有
  `__all__`，合计 149 个名字）

### 已知限制（沿用）

- 事件注册慢这件事本身没被消灭，只是 0.2.34 起不再冻住调用线程。
- 模板匹配跨截图链路取样在非 100% 缩放下不可靠（系统重采样）。
- 短命 STA 线程读桌面根仍可能 `E_INVALIDARG`：三次有界重试后抛带归因的错。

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
