# -*- coding: utf-8 -*-
"""建 0.2.25 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\Python314\\python.exe D:\\spycore\\_release_0225.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.25'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.25-py3-none-any.whl'

BODY = """## 0.2.25 — 把第六份独立复核的 5 条建议落地（两条是真 bug/真开销）

来源：第三方独立复核（针对 0.2.24，自建干净 venv + 自写 Win32 靶窗，**阻断 0 / 严重 0 / 建议 5**）。

### 1. 控件类型写错，现在每个入口都会报错

`control_type_id()` 对未知名字**返回 0 而不抛**（老包抛 `KeyError`）。0.2.24 只在
`locator.level_of()` 里判了一次零 —— 于是 `parse` 那条路照样静默给出 `Level(type=0)`：
条件被悄悄丢掉，搜出来一堆无关元素，比直接报错难查得多。判零已下沉到 `_as_type_id()`
这个所有入口的公共咽喉：

```python
locator.level_of(control_type='NoSuchType')                    # LocatorError
locator.parse([('Control', {'ControlType': 'NoSuchType'})])    # LocatorError（0.2.24 是静默 0）
win.find_first(control_type='NoSuchType')                      # UiaError（0.2.24 是裸 COMError 参数错误）
```

顺带把 `Element` 的条件构造统一翻译：传 `'Button'` 会自己解析成 50000，拼错抛 `UiaError`。
以前把 0 塞进 `property_condition`，provider 回 `E_INVALIDARG`，调用方看到的是「参数错误」，
跟「类型名写错」毫无关系 —— 那条报错等于没报。

### 2. `find_top_window` 快路不再重复读句柄

复核在自建 Win32 HWND Proxy 靶窗上量到：默认 dict 比 `as_element=True` 慢 **2.206×**
（230.43 ms vs 104.63 ms，那个 provider 单次属性读约 20 ms）。原因之一是快路**已知句柄**
（`FindWindowW` 拿的）却还让 provider 又读了一次 `NativeWindowHandle`。现在直接复用：

```python
data = quick.find_top_window('资源监视器')   # hwnd 来自 Win32 快路，不再多读一次属性
```

剩下那部分差距是 `identify()` 要读 5 个属性 —— 那是「要数据」的固有成本，不是浪费。
原生 provider 上单次读约 0.15 ms，这点差别可以忽略：省往返选 `as_element=True`，
要跨线程用 dict。

### 3. 连续滚轮 / 连续 `WM_MOUSEMOVE` 会被 Win32 合并（已写进文档并给了开关）

实测：无间隔连发 `wheel(-1)` + `wheel(2)`，目标窗口只收到一条 `WHEEL delta=120`
（`-120+240`）；`drag(steps=8)` 无间隔发 8 段，目标只收到 2~3 条 `WM_MOUSEMOVE`。
这是消息队列在合成同向事件，不是本层丢包。`drag` 因此新增 `step_delay`：

```python
input.wheel(-1); time.sleep(0.02); input.wheel(-1)   # 要逐格就自己间隔
input.drag(a, b, steps=12, step_delay=0.015)         # 要逐段轨迹就给步进延时
```

默认 `step_delay=0`（一点不睡）：速度交给调用方决定，本层不偷偷加延迟。

### 4. 两条只改文档

- `as_element=True`：主线程没写 `with com_apartment()` 也能拿到活元素并读属性（隐式套间够用），
  但**不要跨线程复用** —— 跨线程只给一条 `RuntimeWarning`（0.2.3 的护栏），值对不对取决于
  隐式 marshaling，别赌。`MIGRATION.md` 已同步。
- `wait` 的 `timeout` 依然**不是硬截止**：预算 0.6 s 实测等 1.063 s，预算 0.8 s 曾等出 6.029 s
  （时间花在单次 COM 调用内部，Python 侧打断不了）。要硬截止请在外面套线程/进程。

### 5. 门禁与验收

- 源码树：**1417 passed / 29 skipped / 323 subtests passed**（0.2.24 是 1402，新增 15 条单测）
- 发布树 `D:\\spycore` 独立跑：**372 passed**，末尾版本守卫 `version = "0.2.25"`
- `pyflakes spycore` 干净
- 干净 venv（`D:\\DoubaoOut\\venv-spycore-0225`，只装轮子 + comtypes + psutil）：
  新版面 5 项全过（控制类型判零三入口、Element 条件翻译、六键含 `hwnd=60949662` 且
  `as_element` 同名、`step_delay` 负值被拒），通用冒烟 14 项全过
- 轮子 168,214 B，31 个文件，无 `*.egg-info` / `bench/` / `*.md`

安装：`pip install spycore-0.2.25-py3-none-any.whl`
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
