# -*- coding: utf-8 -*-
"""建 0.2.32 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_0232.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.32'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.32-py3-none-any.whl'

BODY = """## 0.2.32 — 把 WorkBuddy 独立测试点到的 3 个真缺陷修掉，类型库进包

0.2.31 交付后让另一个 AI（WorkBuddy）自建靶窗、自写 35 条用例做了独立全方位测试：
30 过 5 失败。这一版只吸收其中真正的缺陷，其余（键盘注入被本机会话级钩子拦、DPI 复核）
保留为已知限制。

### 1. `wait` 不该漏裸 COMError（WB 用例 G02b，真缺陷）

元素已失效时 `wait_gone` 抛 `_ctypes.COMError -2147484891`，而同元素读 `name`
正确抛 `UiaStale` —— 两条路径判定不一致。`wait._alive` 现在走 `Element._read_live`
（那里已经把 `_looks_dead` 反向探测、失效判定、HRESULT 翻译做完），再叠一层
`classify` 兜底。`wait_gone` 遇失效元素返回 `True`。

WB 给的复现脚本原样重跑：`wait_gone returned: True`（此前抛 COMError）。

### 2. 新线程首读桌面根偶发 `E_INVALIDARG 0x80070057`（WB 用例 H02/H02b，半解决）

先按"偶发失败"重试，再去找根因。五支探针把口径钉死了：

| 口径 | 结果 |
| --- | --- |
| 每轮新建 6 条 STA 线程、各读一次就退出（60 轮） | 多轮跑出 2/5/6/20/37/38/64 次失败 |
| 6 条**复用**线程连读 180 次 | **0 失败** |
| 同线程内换 2 个新根 | 救不回来 |
| 同线程 `CoUninitialize` + `CoInitialize` 重开套间 | 救不回来 |

结论：坏的是那条**新建后就短命退出**的线程套间，库内修不了。所以这一版交付的是
"有界重试（3 次）+ 可操作归因"，并把契约写进文档：COM 线程要长驻，不要每轮新建。
另外试过"取根加锁 + 探测读串行化"，38 次失败，无效，已回退，不留无效复杂度。

### 3. UIA 类型库不再现场生成（冷启动 64.8~90.5 s → 257 ms）

以前干净环境里第一次跑要 comtypes 现场生成类型库（实测 64.8~90.5 s），现在三份生成物
随包带（`spycore/uiapp/_typelib/`，约 30 万字节），新模块 `typelib.ensure()` 直接加载。

踩到并修掉的三个坑：

- 生成物之间是**属性引用**（`comtypes.gen._944...IUnknown`），只塞 `sys.modules` 不够，
  还要 `setattr(comtypes.gen, short, module)`；
- 绝不能用 `import comtypes.gen.UIAutomationClient` 探"在不在"——comtypes.gen 装了
  meta path finder，一导入就触发现场生成（干净 venv 里就是它卡到 180 s 超时的）；
- 生成物里带精确版本闸 `_check_version('1.5.0')`，comtypes 1.5.1 下直接
  `ImportError: Wrong version`。现在改成按 major.minor 放行。

干净 venv（comtypes 1.5.1）实测 `ensure = vendored 257 ms`。

### 4. 首次事件注册慢：不承诺、直接改默认超时

实测首次注册 **0.3~49 s**（机器上有别的会话在跑时更久），第二次也可能几秒。所以：

- `listen` 默认 `timeout` 从 30 s 抬到 **120 s**（注册是配置类动作，等久点比报错好）；
- `events.prewarm()` 的文档改成实测数字，不再宣称"预热能把它变成毫秒级"；
- 超时提示重写，不再宣称"76 s 一定会发生"。

### 5. 属性/结构事件的 target 用 Element，别只给 hwnd

实测同一窗口：`target=element, properties=['name']` 收得到改名事件；
只给窗口 hwnd（按子树订阅）收不到。README 写清这条，示例改成传 element。

### 6. 门禁自身的 bug

`_team/check_all.ps1` 的 lint 步骤漏了 `-m pyflakes`，实际是在 `python <文件>` 直接执行
源码（`gcs/anchors.py` 一跑就 `attempted relative import`），门禁红过一次才暴露。
已修，`_typelib` 生成物排除 lint、改由 `tests/test_typelib_vendor.py` 真加载守。

### 门禁

- 源码树：**1536 passed / 28 skipped / 330 subtests**
- 发布树（同步后独立跑）：**485 passed / 3 subtests**
- `pyflakes`：干净；死属性门禁：命中 0 处
- 干净 venv 装轮子冒烟：**9/9，连跑 3 轮全过**（版本、类型库三件套、类型库不走生成、
  能力导入、按钮矩形、按图找回 19 ms、焦点事件「注册 0.3~0.6 s」、桌面名册两路口径一致、
  读路径 9.0 ms）

### 已知限制（不是这版能修的）

- 短命 STA 线程读桌面根仍可能 `E_INVALIDARG`：三次重试后抛带归因的错，请用长驻线程。
- 合成键盘注入在某些会话被系统级钩子拦（WB 的 C05b）：换机器/换会话未验证。
- DPI 125%/150% 仍只有 100% 下的独立复核。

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
