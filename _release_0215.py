# -*- coding: utf-8 -*-
"""建 0.2.15 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0215.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.15'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.15-py3-none-any.whl'

BODY = """按第三方独立复核（WorkBuddy，对 0.2.13 轮子自建 venv + 自写 Win32 靶窗，未复用我院任何基线）的 3 条建议逐条处理：1 件真 bug、1 处防御缺口、1 处文档过度归因，另补 1 件 API。

分级：**阻断 0 / 严重 0 / 建议 3**。

## 一、真 bug：探针入口漏出裸 `COMError`

`quick.element_from_handle` / `quick.focused_element` 的 docstring 一直写着「句柄失效返回 `None`」，
但实测对**非法句柄**（`-1` / `99999999` / `12345`）和**已关闭窗口的旧句柄**抛的是裸
`_ctypes.COMError(0x80040201)`，根本没走 `errors.classify()`。`Element.same()` 对非 null 错误同样
直抛裸 `COMError`。也就是说：文档承诺「探针不抛」，实际会抛，而且抛的是本层不该漏出的原始类型。

改法：新增判据 `errors.is_element_gone(exc)` —— 收
`0x80040201` 元素不可用、`0x80070490` 句柄无效、`0x800706BA` / `0x80010108` 目标已退出，
外加 NULL 指针；**不收** `0x80070005`（权限）与 `0x80070057`（参数错）：
那两种不是「没有」，静默成 `None` 会把真问题藏起来。

- 两个探针入口：命中判据回 `None`，其余一律 `raise classify(...) from exc`。
- `same()`：改为 `raise self._translate(exc, 'compare_elements')`。元素失效时报 `UiaStale`，
  **不返回 `False`** —— 返回 `False` 会被调用方理解成「元素换了」，而实际是「元素没了」，
  两者处置完全不同（前者重读状态，后者重定位）。

真机复验：`hwnd = 99999999 / 12345 / -1` 全部 `None`；把靶窗关掉再拿旧句柄，也 `None`；
权限类 `0x80070005` 仍抛 `UiaAccessDenied`，参数错 `0x80070057` 仍抛 `UiaError`（都有单测钉住）。

## 二、防御缺口：`clickable_point()` 可能编出一个 `(0, 0)`

`(POINT, VARIANT_BOOL)` 这种返回形状已经正确检查了 `ok`，但 comtypes 在某些 provider 上会返回
**裸 `POINT`**（没有 `ok` 位）。这时分不清「真的是 (0,0)」和「失败被摊成零值」，旧代码直接返回
`(0, 0)`，与「拿不到回 `None`、绝不编 `(0,0)`」的契约冲突。

改法：裸 `POINT(0,0)` 按「拿不到」处理，返回 `None`；裸 `POINT` 非零值（如 `(123,456)`）与
`(POINT, 1)` 照常返回。本机 15 个顶层窗口都返回元组，所以历史上从未触发——属于纯防御。

## 三、文档过度归因：跨进程口径的「慢 30%」

0.2.13 把「跨进程口径下这批探针慢 1.2~1.3×」整体归因为 COM 套间与进程漂移。复核机器上**不可复现**：
干净 venv 里用 `CoGetApartmentType` 量到两栈都在 `APTTYPE_MAINSTA(3)`，不存在跨套间代理；
8 组跨进程比值最大 **1.071×**，`focused` 跨进程反而更快（0.82 → 0.80）。

改法：README 改成**条件性**表述 —— 要复现那种抬升，必须「两栈套间类型不同」**且**「被测调用本身
1~6 ms」同时成立；本机当年的 1.32× / 1.23× 保留为「本机记录」，不写成跨机器规律。0.2.13 那条
版本记录也一并加了更正注。

## 四、新增 API：`quick.window(title)`

按顶层窗口名**精确**取到活 `Element`，没有则 `None`。此前 `find_top_window()` 只返回 dict
（判在不在用），想从窗口往下搜控件得自己拼 `root_element().find_first(scope=4, name=...)`。

实测：一次 `FindFirst(Children)`，命中 **10.6 ms**，找不到 53 ms；`top_level()` 枚举整个桌面是 870 ms。

```python
with quick.com_apartment():
    win = quick.window('资源监视器')
    tab = win.find_first(name='网络', scope=4)
```

## 五、门禁与证据

| 项 | 结果 |
|---|---|
| `pytest tests` | **1249 passed / 29 skipped / 323 subtests**（新增 `tests/test_probe_gone.py` 25 条） |
| `pyflakes spycore` | 干净 |
| `bench/api_tour.py` | **104 项，FAIL 0** |
| 发布树 `D:\spycore` | 227 passed |
| 干净 venv（`venv-spycore-0215`，只装本轮子 + comtypes 1.5.1 + psutil 7.2.2） | 真机冒烟 **19/19 PASS** |

新增单测钉的就是这三条判据：死了回 `None`、权限/参数错必须抛、裸零值不许当有效点；
外加 `same(None)` 不碰 COM、`element_from_handle(0)` 不发起 COM 调用。

轮子：`spycore-0.2.15-py3-none-any.whl`，**136,436 B**，
SHA256 `E854C8D257FB777112798A67C6A5304D08B90295A538B5C0D118013C7D296697`。

## 六、升级建议

- 有代码依赖「`element_from_handle` 抛 `COMError`」的（几乎不可能，因为与文档相反）：改成判 `None`。
- 用 `el.same()` 做判等的：如果以前偶发 `COMError`，现在会收到 `UiaStale` —— 请按「重新定位」处理，
  别再当「不是同一个元素」。
- 需要「按标题拿窗口再往下搜」的：直接用 `quick.window(title)`，别再自己拼 `find_first`。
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
             f"https://uploads.github.com/repos/{REPO}/releases/{rel['id']}/assets?name={name}",
             raw=blob, headers={'Content-Type': 'application/octet-stream'})
print('asset', asset['id'], asset['browser_download_url'], asset['size'], 'B')
