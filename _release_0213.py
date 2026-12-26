# -*- coding: utf-8 -*-
"""建 0.2.13 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\spycore\\_release_0213.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.13'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.13-py3-none-any.whl'

BODY = """补齐老包里「探针类」的入口，并交付一件新的对标件。顺带修正一条被真机冒烟抓到的契约错位。

## 一、新补的 9 个入口

用干净 venv 枚举老包 2.0.29 的 **295 个模块级符号 / 124 个 Control 方法 / 138 个 WindowControl 方法**，
与 spycore 实际 `def` 名做差集，得到 **132 个候选 / 112 项名义缺口**（其中大量是本不必对齐的
控制台、剪贴板、热键、HWND 工具）。本版只补**只读、语义中性**的一组，理由是它们不改任何既有的
判级 / 匹配语义：

| 入口 | 对应老包 | 契约 |
|---|---|---|
| `Element.same(other)` | `ControlsAreSame` | 走 `CompareElements`，**不比 RuntimeId**（元素重建过就是另一个）；`None` 一律 False |
| `Element.clickable_point()` | `GetClickablePoint` | 拿不到点回 `None`，**不回 `(0, 0)`** |
| `quick.identify(el)` | — | 压成 `{type,name,aid,class_name,runtime_id}` 纯数据，单字段读失败降级空串；`top_level()` / `find_top_window()` 改为复用它 |
| `quick.element_from_point(x, y)` | `ControlFromPoint` | 返回**活 Element**，需在当前线程 COM 上下文里用 |
| `quick.element_from_cursor()` | `ControlFromCursor` | 同上 |
| `quick.element_from_handle(hwnd)` | `ControlFromHandle` | 同上；句柄 0 → `None`，不发起 COM |
| `quick.focused_element()` | `GetFocusedControl` | 同上 |
| `quick.peek_at_point(x, y)` | — | **自带 `com_apartment()`**、返纯数据，任意线程可调，失败 `None`、绝不抛 |
| `quick.peek_at_cursor()` | — | 同上 |

一个刻意的行为差异：`element_from_point` **屏外坐标返回 `None`**。UIA 对屏外点会回主屏桌面根，
老包照单全收——`ControlFromPoint(-1, -1)` 给你桌面根，再拿它去判等 / 判级就是假命中。

## 二、性能：同进程交替口径，持平偏优

补完后先按原有跨进程口径比，比出 `from_point` 1.32×、`clickable` 1.23×——像是我们更慢。换成
新交付的 `bench/api_ab_sameproc.py`（两栈装进**同一个解释器**、new/old **逐次交替**采样 30 次 × 8 轮、
取轮中位）后，同两项变成 0.96× / 1.01×。差的那 30% 是 **COM 套间类型 + 进程漂移**，不是封装成本：
逐层拆开量，`Element` 空包构造 **0.0007 ms**，`element_from_point` 相对裸 `ElementFromPoint` 只多
**0.08 ms**（一次 `tagPOINT` + 一次包装）。

| 场景 | spycore | uiautomation 2.0.29 | 新/老 |
|---|---|---|---|
| `element_from_point` / `ControlFromPoint` | **1.76 ms** | 1.86 ms | **0.95×** |
| `focused_element` / `GetFocusedControl` | **0.93 ms** | 1.09 ms | **0.85×** |
| `clickable_point` / `GetClickablePoint` | 5.33 ms | 5.36 ms | 0.99× |
| `same` / `ControlsAreSame` | 0.180 ms | 0.181 ms | 0.99× |

两项赢在「不建 `Control` 对象」：老包每调一次都要 `CreateControlFromElement` 现造一个带 ControlType
分派的对象树节点。`clickable_point` 与 `same` 是一次纯 COM 往返，谁都省不掉，持平就是上限。

两件对标件的分工写进 README 了：**跨进程看趋势**（贴近真实使用），**同进程判有无短板**（剥掉套间噪声）。

## 三、一条真机冒烟抓到的契约错位

干净 venv 只装轮子跑冒烟时，`clickable_point()` 在**窗口元素**上把 provider 的
`UIA_E_ELEMENTNOTAVAILABLE`（`0x80040201`）翻译成 `UiaStale` 抛了出去——跟 README 写的
「拿不到返回 `None`」直接矛盾。现在 `0x80040201` / `0x80040202`（`UIA_E_NOCLICKABLEPOINT`）
都回 `None`，判据单独放在 `errors.is_no_clickable_point`；**同一条 HRESULT 在 `rect` / `name`
这些属性读路径上仍是 `UiaStale`**，不许被这条判据带偏（单测两边都钉住）。

## 四、一处架构收敛（没有放宽守卫）

点解析原语 `ElementFromPoint` 在工程里只许住在老链漏斗 `live_access` 与新链 `uiapi/session`，
`tests/test_atomic_policy.py` 的 `FunnelGuard` 会扫源码守这条线——本版第一次跑全量门禁就被它拦了
（我在 `quick.py` 里直接发了原语）。处理办法不是放宽测试，而是把原语收敛成
`session.element_at_point(rt, x, y)` **一份实现**，`Session.at_point`、`Session.tree_at_point`、
`quick.element_from_point` 三处共用（原先后两处各抄一份 `try/except + Element()`）。

## 门禁

- `pytest tests`：**1222 passed / 29 skipped / 323 subtests**；`pyflakes spycore` 干净；
  `test_atomic_policy.py` 36 条架构守卫全绿
- `bench/api_tour.py`：**104 项 FAIL 0**（新增 11 项覆盖本版入口：屏外点、句柄 0、`same(None)`、
  `clickable_point` 返回形状、`peek_at_*` 任意线程）
- `bench/live_cache_check.py`：ALL PASS
- 发布树自测 **200 passed**；干净 venv（只装 0.2.13 轮子）真机冒烟 **14/14 PASS**
- 新增单测 15 条，专钉边界：`same(None)` 不碰 COM、provider 说「没点」时不许退化成 `(0, 0)`、
  `element_from_handle(0)` 不发起 COM、屏外点不问 provider、`peek_at_point` 上游抛错返回 `None`、
  `quick` 确实转调会话里的唯一原语、`0x80040201` 在 `clickable_point` 回 `None` 但在 `rect` 仍抛

## 还欠着

- 112 项名义缺口里剩下的（控制台 / 剪贴板 / 热键 / HWND 工具类）暂不补：它们要么与 UIA 无关，
  要么需要新的语义决策，等实物需求出现再说。
- `bench/` 是否长期随包发布仍待定；本版把 `api_ab_sameproc.py` 并入同步清单（现 7 件）。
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
