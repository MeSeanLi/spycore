# -*- coding: utf-8 -*-
"""建 0.2.23 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0223.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.23'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.23-py3-none-any.whl'

BODY = """## 0.2.23 — 动作层补全（中键 / 滚轮 / 拖放 / 取色）+ 截图模块，仍然零图像依赖

老包只有「点一下、敲一下」：鼠标中键、滚轮、拖放、屏幕取色、截图一个都没有，用的人自己拼
`pyautogui` / `PIL.ImageGrab`，多装两三个依赖，还得自己处理 DPI 与坐标换算。这一版把这些补进
本层，**仍然只依赖 ctypes**（不引入 Pillow、不引入 pyautogui）。

### 1. 动作层补全

```python
from spycore.uiapp import input

input.click(400, 300, button='middle')        # 中键：关标签页、CAD 平移
input.wheel(-3)                               # 向下滚 3 格（一格 120；负值向下/向左）
input.wheel(2, x=400, y=300)                  # 先移到该点再滚；不给坐标就不动光标
input.wheel(1, horizontal=True)               # 横向滚：表格横滚、触摸板左右滑
input.drag((100, 100), (600, 500), steps=20)   # 拖放：按下 → 分步移动 → 抬起
input.pixel_color(960, 540)                    # (r, g, b)；所有显示器之外返回 None
```

三个实现细节，都是踩过才知道的：

- **滚轮的负值必须走补码**：`mouseData` 是 `DWORD`，直接传 `-120` 会让 ctypes 抛
  `ArgumentError`，向下滚永远用不了。本层统一 `& 0xFFFFFFFF` 再发。
- **`drag` 的「抬起」放在 `finally`**：移动中途抛异常（目标窗口关了、坐标非法）也必须把
  左键抬起，否则系统停在「按住」状态，后面所有点击都变成拖选。
- **`steps` 不是装饰**：`steps=0` 直接两点瞬移；插件、画布、拖拽上传这类控件认「路径」，
  一次瞬移常常被丢。分步移动按缓动走，和 `human` 开关共用同一套轨迹。

### 2. 新增 `spycore/uiapp/capture.py`：截图与存盘

```python
from spycore.uiapp import capture

shot = capture.grab((0, 0, 1920, 1080))   # 截屏幕一块
shot = capture.grab()                     # 截整块虚拟桌面（多屏一起，含负坐标副屏）
shot = capture.grab_window(win)            # 截窗口：PrintWindow，被挡住也拿得到内容
shot.pixel(10, 20)                         # 图内坐标取色 → (r, g, b)
shot.color_at(970, 560)                    # 屏幕坐标取色
capture.save_bmp(shot, r'D:\\DoubaoOut\\evidence.bmp')   # 24 位 BMP，无外部库
```

- `Shot` 只承诺 `width` / `height` / `pixel` / `color_at` / `to_rgb` / `save`，内部缓冲是
  GDI 原生的 BGRA；要喂别的图像库用 `to_rgb()`（紧凑 RGB，3 字节/像素）。
- `grab_window` 用 `PrintWindow` + `PW_RENDERFULLCONTENT`：窗口被别的窗口盖住也能拿到内容。
  **窗口最小化时**部分程序返回全黑（provider 自己不画），本函数**不**替你还原窗口 ——
  那会改用户的桌面状态，应该由调用方决定。
- 存盘是 24 位无压缩 BMP：每行 4 字节对齐、底行在前、BGR 通道。要 PNG 请在外面用 Pillow 转，
  本包不把图像库变成依赖。

### 3. 实测口径（同机，另有一路训练任务在跑，绝对值按上界看）

| 口径 | 结果 |
|---|---|
| `grab_window`（420×220 窗口） | 中位 **33.4 ms**（min 29.6 / max 36.2） |
| `grab`（同尺寸矩形） | 中位 **33.3 ms** |
| `save_bmp`（420×220） | 277 KB 落盘，测试里限 < 5 s，实测远低于 |
| `pixel_color` | 2.7 ~ 34 ms（受负载影响明显） |
| `grab` 与 `pixel_color` 对账 | 三个采样点**逐点一致**（说明通道与坐标都没偏） |

### 4. 两个被测试当场抓住的真 bug

1. **BMP 通道写反**：第一版 `bmp_bytes` 把通道顺序写成了 RGB，存出来的图红蓝互换。
   单测 `test_bottom_row_written_first_bgr_order` 钉死「底行在前 + BGR」两件事。
2. **`GetPixel` 判不出屏幕外**：Win8 之后 `GetPixel` 对桌面外的点**不一定**返回
   `CLR_INVALID`，本机实测 `(-90000, -90000)` 拿回 `0x00FFFFFF`（纯白）—— 只靠
   `CLR_INVALID` 会把「屏幕外」当成「这块是白的」交给上层。现改为先按虚拟屏幕矩形判边界，
   再取色；文档与实际行为一致。

### 5. 门禁与验收

- 源码树：**1369 passed / 29 skipped / 323 subtests passed**（新增 21 条：18 条单测 + 3 条真机）
- 发布树独立跑：**324 passed**；`pyflakes spycore` 干净
- 干净 venv 装轮子冒烟：12 项全过（版本号、四个新函数签名、三条 `ValueError` 边界、
  真实取色、8×4 截图、`grab_window` + `save_bmp` 落盘 277,254 B）
- 轮子 160,998 B，包内 31 个文件、无 `*.egg-info`、无 `bench/`、无 `*.md`

安装：`pip install spycore-0.2.23-py3-none-any.whl`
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
# 注意：release asset 上传必须用响应里的 upload_url（uploads.github.com）。
# 走 api.github.com/repos/.../releases/{id}/assets 会返回 404，0.2.18 首发踩过。
asset = call('POST',
             rel['upload_url'].split('{')[0] + f'?name={name}',
             headers={'Content-Type': 'application/octet-stream'}, raw=blob)
print('asset id', asset['id'], asset['size'], 'B')
print('done', TAG)
