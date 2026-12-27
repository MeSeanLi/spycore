# -*- coding: utf-8 -*-
"""建 0.2.33 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_0233.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.33'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.33-py3-none-any.whl'

BODY = """## 0.2.33 — 非 100% 缩放实测：三档全绿，并揪出一个真缺陷

这一版不加 API。补的是以前一直挂着的**证据空白**：坐标口径只在 100% 缩放下实测过，
125% / 150% 从来没跑过。现在主屏依次切到 125%、150% 各跑一遍全量，再还原 100% 复跑。

| 检查项 | 100% | 125% | 150% |
| --- | --- | --- | --- |
| 能读到真实 DPI（不感知 DPI 的进程会被虚拟化成 96） | 96 | **120** | **144** |
| 整屏抓图覆盖所有显示器物理并集 | 3840×1080 | 3840×1080 | 3840×1080 |
| `Element.rect` == Win32 `GetWindowRect` | ✅ | ✅ | ✅ |
| 抓图尺寸 == 窗口物理尺寸 | 420×220 | 525×275 | 630×330 |
| 按钮中心按点取控件命中自己 | ✅ | ✅ | ✅ |
| 真实点击落到按钮上（计数递增） | ✅ | ✅ | ✅ |
| 副屏（另一块 96 DPI 屏，混合 DPI）同口径 | ✅ | ✅ | ✅ |

关键事实：**不感知 DPI 的进程在 125% 下会把 1920×1080 的屏报成 1536×864、把 DPI 报成 96**
（150% 下报成 1280×720）。这种错位看起来一切正常，只是坐标整体缩了一圈，只有拿 Win32
物理矩形加真实点击对账才抓得到。spycore 每次读之前把调用线程钉成 per-monitor v2，
所以任何缩放下读到的都是物理像素。

复跑：`python bench/dpi_matrix.py`。

### 1. 修掉的**真缺陷**：截图坐标系与元素坐标系在非 100% 下不同源

`capture.grab_window()` 里的 `GetWindowRect` 和 `capture.virtual_screen()` 里的
`GetSystemMetrics` **没有钉 DPI**。100% 下逻辑值 == 物理值，看不出来；125% 下它们返回
420×220，而 `Element.rect` 返回 525×275，抓图尺寸和元素矩形对不上，还连带把
`find_anywhere(region=...)` 压死。现在这两处（连同 `PrintWindow` 的绘制段）全部包进
`physical_coords()`：**截图坐标系与元素坐标系在任何缩放下都是同一套物理像素**。

新增 `tests/test_rect_win32_live.py` 把这条口径变成真机用例（6 条：rect == GetWindowRect、
新线程里读同口径、抓图尺寸对账、按钮中心按点命中、pin/restore 往返、restore(None) 不抛）。

### 2. 三处测试假红 + 两条测试口径错（都是换缩放才暴露的，代码是对的）

- `test_template_live.py` 在模块导入时记靶窗 HWND，窗口中途被关就变成
  `'NoneType' has no attribute 'find_first'` → 改成每次用前重找，找不到就 skip。
- `test_events_live.py` 靠"抢靶窗前台 + UIA SetFocus"造焦点，后台进程抢不到前台时
  `SetFocus` 是空操作、事件自然不来 → 主用例改成本进程内两个 tk 窗口交替 `focus_force`，
  SetFocus 那条单独留、抢不到前台就 skip。踩到的坑：tk 窗口必须在创建它的线程里
  `destroy()`，否则 `_default_root` 被换掉，后面的 GCS 配置对话框用例会报
  `image "pyimageNN" does not exist`。
- `_team/check_all.ps1` 加"靶窗自举"：跑全量前若两个靶窗不在就自己起，避免"环境没开"
  被算成跳过、把用例数压下去（曾掉到 1511 passed / 58 skipped）。
- `test_dpi.py` 两处 `places=6` 断言 tk 的 `scaling` 精确等于常量——tk 自己存这个值就有
  量化误差（回填 1.3333 读回 1.3346），改 `delta=0.002`，真漂移是 0.1 量级仍抓得住。
- `test_find_anywhere_in_region` 拿 `PrintWindow` 的图当模板、到屏幕 `BitBlt` 的图里找：
  100% 下两条路像素完全一致所以能过，非 100% 时 DPI 不感知的程序会被系统拉伸重采样，
  两条路的像素本来就不该相等。改成同一路取样，这条用例才是在测坐标换算。

**给使用者的口径**：做模板匹配时，模板和待搜图要来自**同一路截图**（要么都用
`grab_window`/`PrintWindow`，要么都用 `grab(rect=)`）。缩放不是 100% 且目标程序 DPI
不感知时，跨路取样必然不等，这是系统行为，不是库的问题。

### 3. 一条做不通的路线（留档，别重试）

想用 `DisplayConfigSetDeviceInfo` + `DISPLAYCONFIG_DEVICE_INFO_{GET,SET}_SOURCE_DPI_SCALE`
直接程序化改缩放：本机无论 `header.id` 填 source 还是 target、无论 GET 还是 SET，一律
`ERROR_INVALID_PARAMETER (87)`，脚本还崩过一次 `0xC0000005`。改缩放只能走「设置」界面
（`_team/_probe_set_scale.py` 用 spycore 自己点下拉框，顺带也是一次 XAML 靶测）。

### 门禁

- **100% / 125% / 150% 三档各跑一遍全量：三档都是 1543 passed / 28 skipped / 331 subtests**
- 发布树（同步后独立跑）：486 passed / 3 subtests
- `pyflakes` 干净；死属性门禁命中 0 处
- 干净 venv 只装轮子冒烟：**12/12 全过**（含新增三条口径对账：抓图尺寸 == 元素 rect
  物理宽高、抓图 origin == rect 左上角、区域抓图与窗口抓图同尺寸同原点）

### 已知限制

- 模板匹配跨截图链路取样在非 100% 缩放下不可靠（见上，属系统重采样）。
- 短命 STA 线程读桌面根仍可能 `E_INVALIDARG`：三次有界重试后抛带归因的错，请用长驻线程。
- 机器负载高时首次事件注册很慢（本轮同机实测到 240 s）：注册是配置类动作，
  长任务请自己放大 `timeout=`，或用 `events.prewarm()` 把这段记到启动账上。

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
