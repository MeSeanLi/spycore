# -*- coding: utf-8 -*-
"""建 0.6.0 的 Release 并上传轮子 + sdist（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_060.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.6.0'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
ASSETS = [
    r'D:\ControlCatcher\dist_pkg\spycore-0.6.0-py3-none-any.whl',
    r'D:\spycore\dist_sdist\spycore-0.6.0.tar.gz',
]

BODY = """## 0.6.0 — 文档与分发：示例能被机器跑、源码包能自证

这一版不动运行时，动的是「别人拿到手能不能用起来」：示例、API 文档覆盖、源码包
内容、元数据检查，四件事全部变成门禁。公开面仍然 28 个模块 / 229 个名字。

### 三件新东西

1. **`examples/` 九个自包含示例**：最小自检 → 顶层窗口名册 → 找窗口读矩形 →
   整树快照 → 动作层 → 等待 → 事件 → 截图与按图找点 → 屏幕点反查。
   缺环境的打印 `SKIP` 退 0，不算失败。
   门禁 `tests/test_examples_run.py` 每次真跑一遍，并断言 README 逐个列出文件名
   ——示例腐烂得比代码快，不跑就会变成谎话。
2. **`tests/test_api_docs_coverage.py`**：解析 `api_surface.txt` 与 `API.md`，断言
   模块集合一致、名字集合一致、每个 callable 摘要有实质内容、`API.md` 声明自己
   是自动生成的。「文档全覆盖」从人记得住变成机器抓得住。
3. **sdist 能自证**：新增 `MANIFEST.in`，源码包带 README / LICENSE / `pkg/API.md` /
   `api_surface.txt` / `examples/` / `bench/` / `tests/`。

### 写示例时修掉三处 API 口径错（原来错在示例，不是库）

- `Element.children` 是**方法**，要 `children()`；
- `uiapi.build_tree(root, ...)` 返回 `tuple[Node, bool]`，第二项是 truncated；
- `screen.contains_point(x, y, bounds=None)` 是三个参数。

另澄清一处语义：`wait.wait_until` 返回 **predicate 的返回值本身**（不是耗时），
`wait_change` / `wait_value` 才返回秒数。

### 验收

| 项 | 结果 |
|---|---|
| `twine check`（轮子） | **PASSED** |
| `twine check`（sdist） | **PASSED** |
| sdist 回建轮子 vs 直打轮子 | 38 文件 / 272,633 B / 每文件 SHA256 全等 |
| 干净 venv 从 **sdist** 装 → 冒烟 | **29 项全过** |
| 源码树全量门禁 | **1575 passed / 30 skipped / 397 subtests** |
| 发布树（本仓库） | **526 passed / 68 subtests** |

源码包与直接打的轮子回建结果逐字节一致，说明 sdist 不缺文件——不是「打出来了」
就算完，是要证明它能重新长出同一个轮子。

### 安装

```bash
pip install https://github.com/MeSeanLi/spycore/releases/download/v0.6.0/spycore-0.6.0-py3-none-any.whl
```

也可以装源码包：`pip install spycore-0.6.0.tar.gz`（sdist 里带示例与测试，可离线复跑）。

### 已知未了

- 多屏**混合缩放真机**数据仍未取得：本机改单屏缩放需注销才生效，三种提交方式
  （UIA Select / 真实点击 / 键盘）都不提交，已有证据为注入单测 + 轮子冒烟。
- PyPI 仍无凭据，分发只走 GitHub Release；CI workflow 因 token 缺 `workflow`
  作用域推不上去。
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
