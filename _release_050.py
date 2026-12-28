# -*- coding: utf-8 -*-
"""建 0.5.0 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_050.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.5.0'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.5.0-py3-none-any.whl'

BODY = """## 0.5.0 — 启动延迟收口：把「新进程要付的白钱」全部砍掉

0.4.0 把单次调用做到「落后 0 项」以后，唯一还明显落后的是**启动**：老包
`import uiautomation` + 第一次 `Exists` 合计 210~219 ms，我们 278 ms。这一版
只干这一段，公开面一个名字都没动。

### 三笔账，逐笔落地

1. **类型库编译结果落盘缓存**。我们的类型库走自定义加载链（读源码→打补丁→
   `compile()` 三十万字符），标准 `__pycache__` 从来用不上，每个新进程白编一次
   （实测 86 ms）。现在缓存键 = 源 mtime_ns + size + 生成物声明版本 + comtypes
   major.minor + py 版本 + 模块名，命中直接 `marshal.loads` 执行。
   缓存坏了 / 版本不符 / 目录不可写 → 静默回退重编译，**永不抛**。
2. **顶层再导出改 PEP 562 懒取**。`import spycore` 原先会 `from .live_access
   import ...` 把整个 uiapp/uiapi 栈拖进来（220 ms），现在 12 ms；
   `__all__` / `from spycore import X` / `dir()` / 不存在名字抛 AttributeError 全不变。
3. **绑定走 `comtypes.CoCreateInstance` 快路**。`comtypes.client` 一导入就拉起
   `_generate` / `_code_cache` / `tools.codegenerator`（48 ms），类型库已在包里时
   全白付。快路失败自动退回 `comtypes.client.CreateObject`。

顺带修掉一个被第 3 条暴露出来的真坑：`comtypes.gen` 不是装好 comtypes 就有的
目录，它由 `comtypes.client` 那条线懒创建。干净 venv 里没了那次导入直接
`ModuleNotFoundError`，整条 vendored 路径失效——现在由 `typelib._gen_pkg()`
自己兜底造挂载点，真要走 `generated` 时再拆掉还给 comtypes。

### 数据（交替 5 轮取中位，同机同日）

| 段 | spycore | uiautomation 2.0.29 | 比值 |
|---|---|---|---|
| import（到 `quick` 可用） | **95.7 ms** | 113.5 ms | **0.84×** |
| warmup（建 IUIAutomation + 桌面根） | 49.8 ms | 0（老包挪到第一次找窗） | — |
| 按名找顶层窗口 | **4.4 ms** | 57.9 ms | **0.08×** |
| **栈内合计** | **200.8 ms** | **219.4 ms** | **0.92×** |
| 整进程墙钟（体感） | 329 ms | 344 ms | 0.96× |

老包没有 `warmup()` 这个入口，比总额才公平。首轮报数为 0.95×，老包两轮飘 ±5%，
我们两轮都在 200~201 ms。

### 门禁

- 源码树：**1567 passed / 31 skipped / 349 subtests**（新增 `tests/test_typelib_cache.py`
  6 条、`tests/test_lazy_entry.py` 5 条；死属性门禁 0 处；pyflakes 干净）。
- 发布树：507 passed / 1 skipped。
- 干净 venv 冒烟：**22 项全过**（新增「缓存落盘 3 份」「第二次不重编译」
  「import 不拖栈」「绑定不导入 comtypes.client」）。

### 已知未了

- 多屏**混合缩放真机**数据仍未取得：本机改单屏缩放需注销才生效，三种提交方式
  （UIA Select / 真实点击 / 键盘）都不提交，已有证据为注入单测 + 轮子冒烟。
- PyPI 仍无凭据，分发只走 GitHub Release。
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
