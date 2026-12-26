# -*- coding: utf-8 -*-
"""建 0.2.17 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0217.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.17'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.17-py3-none-any.whl'

BODY = """消化第三方（WorkBuddy）对 **0.2.15 轮子**的独立复核建议。那份报告的分级是
**阻断 0 / 严重 0 / 建议 3**：四项重点验证全部通过，5 项防退化回归无退化，
wheel 30 文件与 commit 逐字节一致。三条建议里有两条是**真契约/防御缺口**，
一条是文档口径，本版逐条改到源头。

## 1. 修：`Runtime.compare_elements` 把「指针空了」当成了「不是同一个」（建议-①）

此前的实现里，`CompareElements` 抛 `NULL COM pointer access` 时直接
`return False`。这与 `Element.same()` 的契约冲突——那个函数承诺「任一方失效抛
`UiaStale`，绝不返回 `False`」，因为：

- `False` 的含义是「元素换了」，调用方会去按定位链重找；
- `True` 的含义是「就是它」；
- 「元素没了」必须让调用方走重定位分支，静默回 `False` 会把它送进错误的处置路径
  （尤其跨进程 provider 用 NULL 表达失效的时候）。

改法：`NULL COM pointer access` 按失效抛 `UiaStale(op='compare_elements')`。
**Python 层传 `None` 仍回 `False`**（那是真的「不是同一个」），其余错误照旧原样
上抛，由 `Element.same()` 统一翻译成 `UiaAccessDenied` / `UiaStale` 等。

| 输入 | 0.2.15 | 0.2.17 |
|---|---|---|
| `CompareElements` 抛 NULL 指针 | `False` | **`UiaStale`** |
| `same(None)` | `False` | `False`（不变） |
| `CompareElements` 抛 `0x80070005` | 原样上抛 → `UiaAccessDenied` | 不变 |
| `CompareElements` 返回真 | `True` | `True`（不变） |

## 2. 修：`quick.window()` 把权限错吞成了「没有这个窗口」（建议-③）

原来 `window()` 是 `except Exception: return None`。权限不足（`0x80070005`）、
参数错（`0x80070057`）也会变成 `None`，上层永远查不出为什么找不到。

现在只对**「找不到 / 元素已失效」**回 `None`：`UiaStale` 一族、`errors.is_element_gone`
认的四个 HRESULT、NULL 指针。权限与参数错抛翻译后的
`UiaAccessDenied` / `UiaError`（`op='quick.window'`），与
`element_from_handle` / `focused_element` 的取舍完全一致。

## 3. 文档：明确 HRESULT 分工与耗时口径（建议-②）

- `0x80040201` `UIA_E_ELEMENTNOTAVAILABLE` → `UiaStale`；
  `0x80040202` `UIA_E_NOCLICKABLEPOINT` → `UiaError`。
  两者在 `clickable_point()` 上都回 `None`（判据 `errors.is_no_clickable_point`），
  但在 `rect` / `name` 等属性路径上**照抛不吞**。
- `quick.window()` 的「9.7 ms」标明是**作者机空载口径**。复核机同条件实测
  `quick.window` **27.43 / 27.83 ms**、`find_top_window` **46.89 / 48.28 ms**
  （约 1.7×，差值来自后者多做 `identify()` 的 5 次属性读）。绝对值随桌面窗口数
  与 provider 封送开销走，不要当常数用。

## 门禁

| 项 | 结果 |
|---|---|
| `pytest tests` | **1264 passed / 29 skipped / 323 subtests**（新增 12 条：NULL→`UiaStale`、`None`→`False`、其余原样上抛、`same()` 走通；`window()` 的三种 `None` 与三档照抛） |
| `pyflakes spycore` | 干净 |
| `bench/api_tour.py` | 104 项，FAIL 0 |
| 发布树 `D:\\spycore` | 239 passed，版本守卫通过 |
| 干净 venv `venv-spycore-0217` | 真机冒烟 **19/19 PASS**（含非法句柄→`None`、关窗后旧句柄→`None`、`quick.window` 命中与未命中） |

轮子：`spycore-0.2.17-py3-none-any.whl`，**139,226 B**，
SHA256 `948568BB915140914171EE791DC171703EB57BDA26D22C8FC2CC152597C6EE47`。

## 升级建议

- 以前靠 `same()` 返回 `False` 判断「元素失效」的代码：改成捕 `UiaStale`。
  这类代码本来就拿不到正确信号（provider 用 NULL 表达失效时静默回 `False`），
  现在会明确抛出。
- 以前靠 `quick.window()` 返回 `None` 判断「没权限」的代码：现在会收到
  `UiaAccessDenied`。那本来就不是「没有这个窗口」，应当分开处理。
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
             f"https://api.github.com/repos/{REPO}/releases/{rel['id']}/assets?name={name}",
             headers={'Content-Type': 'application/octet-stream'}, raw=blob)
print('asset id', asset['id'], asset['size'], 'B')
print('done', TAG)