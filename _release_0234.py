# -*- coding: utf-8 -*-
"""建 0.2.34 的 Release 并上传轮子（GitHub REST API）。

用法：
    $env:GITHUB_TOKEN='...'
    D:\Python314\python.exe D:\spycore\_release_0234.py <commit_sha>
"""
import json
import os
import sys
import urllib.request

TOKEN = os.environ['GITHUB_TOKEN']
REPO = 'MeSeanLi/spycore'
TAG = 'v0.2.34'
COMMIT = sys.argv[1] if len(sys.argv) > 1 else ''
WHEEL = r'D:\ControlCatcher\dist_pkg\spycore-0.2.34-py3-none-any.whl'

BODY = """## 0.2.34 — 事件注册不再冻住调用线程（`listen_nowait`）

0.2.33 在同一台机器上实测到：进程里第一次注册事件在机器忙时要 **240 秒**才返回
（0.2.32 空载口径是 0.3~49 s）。同步的 `listen()` 会把调用线程一起冻住 4 分钟——
对一个要装到别人机器上的库来说，这不能接受。

### 新增：`EventBus.listen_nowait()`

参数和 `listen()` 完全一样，**但不等注册完成**，立刻返回 `PendingSubscription`，
注册照旧跑在事件线程上。

```python
bus = spycore.uiapp.events.EventBus()
pending = bus.listen_nowait('FocusChanged')   # 立刻返回
do_your_other_work()                          # 注册在后台进行
sub = pending.wait(timeout=300)               # 真要用再等，拿到普通 Subscription
```

| 成员 | 行为 |
| --- | --- |
| `done` | 注册有没有结论（成功或失败） |
| `subscription` | 完成后拿到订阅；没完成回 `None`，不抛 |
| `wait(timeout=None)` | 等注册完成；超时抛带归因的 `UiaError`，原始异常原样抛 |
| `cancel()` | 放弃订阅；注册还在路上也能取消（注销排在同一队列，FIFO 保证顺序） |
| `with pending as sub:` | 等价 `wait()`，退出时 `cancel()` |

两条设计约定：

1. **参数错误在返回前就抛**（例如给全局的 `FocusChanged` 传 target），不把错藏进
   `wait()`——异步化只该异步「等待」，不该异步「校验」。
2. 注册失败原样抛，消息里带「注册 N 秒未返回」的归因与建议，不静默吞。

老代码不受影响：`listen()` 行为未变，仍是同步等待。

### 门禁

- 源码树：**1545 passed / 30 skipped / 331 subtests**（新增 4 条真机用例：
  「立刻返回」的耗时上界、同步与异步订阅并存互不干扰、注册未完成即取消、参数错立刻抛）
- 发布树（同步后独立跑）：490 passed / 3 subtests
- `pyflakes` 干净；死属性门禁命中 0 处
- 干净 venv 只装轮子冒烟：**13/13 全过**，其中 `listen_nowait` 返回 **1 ms**、
  wait 后照样收到焦点事件

### 已知限制

- 注册慢这件事本身没被消灭，只是不再冻住你的线程：机器忙时 `wait()` 仍要等到注册
  真正返回。长任务请自己给足 `wait(timeout=)`。
- 模板匹配跨截图链路取样在非 100% 缩放下不可靠（0.2.33 已写明，属系统重采样）。
- 短命 STA 线程读桌面根仍可能 `E_INVALIDARG`：三次有界重试后抛带归因的错。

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
