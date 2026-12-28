# -*- coding: utf-8 -*-
"""建 0.8.0 的 Release 并上传轮子 + sdist（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_080.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.8.0'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
ASSETS = [
    r'D:\ControlCatcher\dist_pkg\spycore-0.8.0-py3-none-any.whl',
    r'D:\ControlCatcher\dist_sdist\spycore-0.8.0.tar.gz',
]

BODY = """## 0.8.0 — 独立验收五条全部闭环

第三方独立验收（另一个 AI 在自己的 venv 里从轮子装、自己写 Win32 靶窗、11 条用例）
报回 5 条问题：1 条严重、2 条一般、2 条建议。这一版逐条对账，没有一条被「下版再说」。

### 唯一的严重项：窗口/控件销毁后静默失效（S1-1）

Win32 provider 面对**已销毁**的 HWND 不抛 COM 异常，而是照常回默认值：名字空串、
矩形全零、`IsEnabled` 真。于是「元素没了」被读成「元素正常但属性为空」，`same()` 回
False 不抛，`wait_gone` 永远等不到 —— 与「不把读不到当成没有」的承诺正相反。

现在 `element.py` 给每条属性记「以前读到过非空值」，之后再读到空值时探一次
`IsWindow(NativeWindowHandle)`：句柄没了就抛 `UiaStale`。`same()`、`wait._alive`
接同一条判据（模块级 `hwnd_gone(element)`）。从没读到过非空值的新元素不探、不误报。

### 性能项查清后「不改」（S2-1）

独立验收量到 `find_first(name=...)` 稳定 1.12×。拆解基准
`bench/find_first_probe.py` 显示差别在 provider 侧：`raw_children()` 一次枚举整层
1.54 ms、单次 `name` 仅 0.019 ms、walker 三跳 0.83 ms，而 `FindFirst` 单次在
0.77~1.48 ms 之间随忙率漂。试过在 `locator.find_first` 前插 raw walker 早停：全量测
下来没有更快，反而在深度 1 上多一次整层枚举、并弄红两条既有契约。**撤销该改动**，
理由与数字写进代码注释，不留给下一个维护者重走一遍。

### 两条口径写进文档

- **连续 / 间断调用必须分列**（S2-2）：同一台机器上连续调用三项全领先
  （0.774× / 0.834× / 0.603×），间断 100 ms 的 `Toggle` 却是 2.729×（p25~p75 宽到
  0.365~3.029）。混成均值会凭空造出领先或落后。
- **套间契约**（S3-2）：护栏管「对象跨线程」，不管「套间类型」。MTA 里
  `Runtime.bind()` 合法；`SPYCORE_STRICT_THREAD=1` 只对「A 线程的 `Element` 拿到
  B 线程用」抛 `UiaWrongThread`。

### 文档自相矛盾加机器门禁（S3-1）

README 现状段写 29 模块 / 235 名字，「兼容性与弃用」节还留着 0.4.0 的 28 / 229。
已改文，并新增 `tests/test_readme_counts.py` 3 条：从 `api_surface.txt` 数出公开名字
总数与现状段对齐，现状段不许再出现旧口径（历史章节里的旧数字是当时事实，不动）。

### 验收

| 项 | 结果 |
|---|---|
| 源码树全量门禁 | **1592 passed / 30 skipped / 410 subtests** |
| 发布树（本仓库） | **543 passed / 80 subtests** |
| `twine check`（轮子 / sdist） | 均 **PASSED** |
| 干净 venv 从 sdist 装 → 冒烟 | **37 项全过**（含真 HWND 销毁判据） |
| 公开面 | 29 模块 / 235 名字（一个名字都没动） |

### 已知未了

- PyPI 无凭据，只走 GitHub Release；CI 因 token 缺 `workflow` 作用域仍推不上去。
- 1.0.0 前还需一次针对 S1-1 的第三方复验（本轮修完未复验）。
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
