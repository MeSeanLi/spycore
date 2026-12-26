# -*- coding: utf-8 -*-
"""建 0.2.27 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\Python314\\python.exe D:\\spycore\\_release_0227.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.27'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.27-py3-none-any.whl'

BODY = """## 0.2.27 — 常用操作再逐个过一遍，顺手修掉一个易用性坑

### 1. `element.pattern()` 收名字了，拼错会告诉你可用名

```python
btn.pattern('Invoke')      # 0.2.27 起可用；以前 str 被直接丢给 comtypes
btn.pattern(10000)         # int 照旧，与名字共用同一个缓存槽
```

0.2.26 及以前传名字报的是 `argument 1: TypeError: 'str' object cannot be interpreted
as an integer` —— 跟「名字对不对」毫无关系，等于没报。现在名字走 `pattern_id()` 翻译，
拼错抛 `UiaError` 并列出可用名（`未知 Pattern 名 'Invok'（可用 Value、Text、Invoke、…）`），
而且**不去撞那次注定失败的跨进程往返**。

### 2. 常用 7 项的同口径账（新增 `bench/micro_common.py`）

本层 vs `uiautomation 2.0.29`，各 3 轮取轮中位：

| 项 | 本层 ms | 老包 ms | 比值 |
|---|---|---|---|
| `name` 单属性读 | 0.117 | 0.130 | 0.90 |
| `rect` 单属性读 | 0.117 | 0.112 | 1.04 |
| 取 Pattern（Invoke） | 0.001 | 0.173 | **0.006** |
| `children()`（5 个子级） | 11.32 | 10.93 | 1.03 |
| `element_from_point` | 4.21 | 3.27 | 1.29（跨进程噪声） |
| 点框 + 键入 10 字符 | 4.60 | 217.11 | **0.02** |
| 截图（同矩形 160×32） | 16.60 | 16.56 | 1.00 |

取 Pattern 快 170× 是因为结果记在元素上（同一个控件反复要同一个 Pattern 是常态，
动作与状态读都走这条）；键入快 47× 是老包每字符硬睡 0.01 s。

### 3. 两条口径陷阱，都写进脚本注释了

- `from_point` 的 1.29× 是**跨进程噪声**：两栈各自 `CoInitializeEx` 的套间不同，
  跨套间调用要过代理。同进程逐次交替是 0.98×（`bench/api_ab_sameproc.py` 早有同一结论）。
  **判短板只看同进程，跨进程只看趋势。** 本层分解显示 `element_from_point` 相对裸 COM
  只多 0.08 ms，多出来的部分不在封装里。
- 第一版拿**全屏截图**（3840×1080）和**控件矩形截图**（160×32）比，得出 4.15×「更慢」，
  是假的。改成同矩形后 1.00×。**比截图必须同矩形。**

### 4. 测试护栏：版本过渡期不再要求入口「有且只有一个」

`test_package_boundary` 原本断言入口文件只能有一个，V155/V156 并存时直接红。
改成「每一个入口都必须是薄壳」（不含 `class ComWorker`、不含 `COINIT_STA = 2`）：
守的还是那条真不变量，不再被版本号牵着走。

### 5. 门禁与验收

- 源码树：**1423 passed / 30 skipped / 325 subtests passed**
- 发布树 `D:\\spycore` 独立跑：**378 passed**，末尾版本守卫 `version = "0.2.27"`
- `pyflakes spycore` 干净
- 干净 venv（`D:\\DoubaoOut\\venv-spycore-0227`，只装轮子 + comtypes + psutil）真机冒烟 **7/7**：
  版本号、`pattern("Invoke")` 真取到 `IUIAutomationInvokePattern`、名字与 id 同槽、
  拼错抛 `UiaError` 并列可用名、`move_to` 仍像素精确 `(168,163)`、坐标点击计数 +1、
  `PatternId` 关键值未被抄错
- 轮子 171,884 B，31 个文件，无 `*.egg-info` / `bench/` / `*.md`

安装：`pip install spycore-0.2.27-py3-none-any.whl`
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
# release asset 上传必须用响应里的 upload_url（uploads.github.com）；走 api.github.com 会 404。
asset = call('POST',
             rel['upload_url'].split('{')[0] + f'?name={name}',
             headers={'Content-Type': 'application/octet-stream'}, raw=blob)
print('asset id', asset['id'], asset['size'], 'B')
print('done', TAG)
