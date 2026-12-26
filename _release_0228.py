# -*- coding: utf-8 -*-
"""建 0.2.28 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\Python314\\python.exe D:\\spycore\\_release_0228.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.28'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.28-py3-none-any.whl'

BODY = """## 0.2.28 — 坐标口径统一、判级不再猜、长搜索可硬截止

这一版没有新 API 名字，改的全是「结果对不对」和「等不等得起」。

### 1. 对外坐标一律物理像素（高 DPI 不再错位）

新增 `spycore.uiapp.screen.physical_coords` 上下文管理器，在六个出口处把线程临时
切到 per-monitor DPI aware、用完还原：`Element.rect`、`Element.clickable_point`、
`input.cursor_pos`、`input.pixel_color`、`capture.grab`、`quick.element_from_point`。

进程若被声明成 DPI unaware（很多老宿主是），UIA 返回的矩形会被系统按 96 DPI 虚拟化，
点下去就歪；现在不论宿主怎么声明，读出来的都是物理像素，与 `capture.grab` 的位图同一坐标系。

代价实测：pin+restore 一对 **2.26 µs**（`bench/dpi_coords.py`，96 DPI 下三模式
`raw`/`lib` 全等：虚拟屏 3840×1080、控件矩形、光标坐标、命中判定都对得上）。

**诚实说明**：本机两块屏都是 96 DPI，Windows 没有公开 API 改每显示器缩放
（`SPI_SETLOGICALDPIOVERRIDE` 在 Win10 无效），所以 125%/150% 下的收益**还没在真机量到**；
96 DPI 只证明「没回归」。这段结论写在 `bench/dpi_coords.py` 的 docstring 里。

### 2. `E_ACCESSDENIED` 判级：三段证据，不再一刀切

以前只要读属性回 `E_ACCESSDENIED` 就当控件已失效。可是提权窗口、UWP 宿主、
部分 Chromium 子进程会稳定回这个错，而控件活得好好的——于是「验证」功能会把好控件判死。

现在 `_looks_dead()` 走三段：

1. 缓存里有 `process_id` → `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` 探活；
   连 OpenProcess 都回 5（拒绝访问）也算活。
2. 无缓存 → 直接探针读 `ProcessId`，读通即活。
3. 探针也拒绝访问 → 看新字段 `_was_readable`：「以前读到过」判失效，「从没读到过」按权限不足报错。

三种结论在异常类型上分开（失效 / 权限 / 其他 COM 错），上层不再把权限问题当控件消失。

### 3. `find_first(cached=True)` 会在本地复核一遍

`cached=True` 的老行为是「只要树缓存里有这个 runtime 就直接交出去」。缓存可能过期
（控件被复用、文本改了），交出去就是点错控件。新增 `_cached_match()`：只用手上已有的
缓存字段比对 `name / class_name / automation_id / control_type`，返回 `True / False / None`
（`None` = 缓存里没有该字段，判不了，照旧放行）；判 False 时返回 `None` 并每 runtime
抛一次 `RuntimeWarning`。**代价是零次跨进程往返**，全部命中本地字典。

### 4. `wait.run_with_deadline()`：长搜索可以设硬上限

```python
from spycore.uiapp import wait
wait.run_with_deadline(lambda: root.find_all(...), timeout=0.05, what='全量搜索')
```

守护线程 + `Event.wait(budget)`，到点抛 `UiaTimeout`（带 `.elapsed` / `.budget` /
`.hard=True`）；后台若抛异常原样带回主线程。

真机账（`spycore-bulk-target`，426 节点，结果落 `deadline_028.json`）：
全量搜索 **1.235 s**，给 0.05 s 预算时 **0.052 s** 返回。

三条代价写在 docstring 里，别踩：线程杀不掉（只能放手，调用方要能接受泄漏一次 COM 调用）；
`call` 内部必须自己取 `thread_runtime()`；别用它包动作类调用（点一半被打断更危险）。

### 5. 分发与元数据

- `spycore/py.typed`（PEP 561），随包安装，下游 mypy/pyright 能直接看到类型。
- `pyproject.toml` 补全 `[project.urls]`（Homepage / Repository / Issues / Changelog /
  Source）、classifiers（Windows 10/11、Python 3.10–3.13、`Typing :: Typed`、
  `Environment :: Win32 (MS Windows)`、`Topic :: … :: User Interfaces`）与 keywords。
- README 加 license / python / status 徽章与 `<a id="changelog"></a>` 锚点。
- `.github/workflows/tests.yml` 已写好（Windows runner：pyflakes、pytest 3.11/3.13 排除
  需靶窗的 `*_live.py`、`build` + `twine check`、断言轮子里有 `py.typed` 与 `LICENSE`），
  但**尚未推入仓库**：GitHub 拒绝 `.github/workflows/**` 的推送，除非令牌带 `workflow`
  作用域，当前经典 PAT 只有 `repo`。换令牌后一次同步即生效，届时再挂 CI 徽章。

### 6. 门禁与验收

- 源码树：**1442 passed / 30 skipped / 325 subtests passed**（新增 `test_physical_coords.py`
  6 条、`test_semantics_028.py` 13 条、`test_deadline_028.py` 6 条）
- 发布树 `D:\\spycore` 独立跑：**403 passed**，末尾版本守卫 `version = "0.2.28"`
- `pyflakes spycore` 干净
- 干净 venv（只装轮子 + comtypes + psutil）真机冒烟 **7/7**：版本、`py.typed` 随包、
  `physical_coords` 进出、靶窗 rect 中心与光标同口径 (270,170)、`pattern('Invoke')`、
  硬截止 107 ms 内返回、`find_first(cached=True)` 命中 BTN
- 轮子 178,631 B，32 个文件（比 0.2.27 多 `py.typed`），不含 `bench/` / `*.md`

安装：`pip install spycore-0.2.28-py3-none-any.whl`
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
