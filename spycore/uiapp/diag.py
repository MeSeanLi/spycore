"""降级路径自暴露：哪条快路没走成、退到了哪条兜底路，都能数出来。

为什么要有这个模块
------------------
「慢」和「错」长得太像。UIA 里几处为了快而设的快路（96 DPI 免钉上下文、句柄
反查、一次 Descendants 探候选、模式动作、类型库落盘缓存），一旦静默失效，
表现只是**变慢**或**结果略差**——不抛异常、不留痕迹，最后被当成「性能问题」
查一整天（0.4.0 之前的 ``rect`` 落后就是这么来的）。

所以这里做一件很小的事：每条降级路径被走到时 ``record()`` 记一笔。计数不试图
精确到微秒，只回答「这条兜底路今天有没有被用到」——用到就说明快路没生效，
该看的是为什么，而不是调参。

口径
----
- 只记**降级与兜底**，不记正常路径：正常路径不进这里（否则计数器会变成
  性能日志，还拖慢快路）。
- 进程级、累积、不自动清零；``reset()`` 手动清。
- 线程安全（单锁，键很少）。
- **永不抛**：计数失败不能反过来打断自动化。``record()`` 里任何异常都吞掉。

典型用法::

    from spycore.uiapp import diag

    diag.reset()
    ... 跑一段业务 ...
    print(diag.counters())          # {'action.point_fallback': 3, ...}
    print(diag.describe('action.point_fallback'))

``counters()`` 里出现某个键，就说明对应的快路没走成；``REASONS`` 是全集，
``tests/test_diag.py`` 会扫描源码确认「每个 ``record()`` 用的键都在 ``REASONS`` 里」
且「``REASONS`` 里没有没人用的键」，两边对齐不了就门禁红。
"""

from __future__ import annotations

__all__ = ('REASONS', 'record', 'counters', 'reset', 'describe', 'total')

import threading

#: 每条降级路径的键 → 人话说明。新增埋点必须同时在此登记，
#: 否则 ``tests/test_diag.py`` 的「键在表里」那条会红。
REASONS = {
    'action.pattern_refused': 'Invoke/LegacyIAccessible 模式存在但拒绝执行，换下一条路',
    'action.point_fallback': '模式动作都不可用（或无 Invoke），退到坐标点击',
    'runtime.create_fallback': 'comtypes 核心快路建 IUIAutomation 失败，退回 comtypes.client',
    'typelib.cache_miss': '类型库编译结果缓存未命中（首跑或源变了），重新编译',
    'typelib.cache_unwritable': '缓存目录不可写，退回系统临时目录或干脆不缓存',
    'quick.hwnd_fastpath_fail': '句柄反查窗口失败或名字对不上，退回按标题慢路',
    'locator.probe_fallback': '一次 Descendants 探候选不适用，退回逐层慢路',
    'screen.fastpath_off_mixed': '多屏 DPI 不一致，96 快路关闭（坐标改钉 per-monitor v2）',
    'screen.fastpath_off_unknown': 'DPI 判不出来，保守关闭 96 快路',
    'action.verify_no_id': 'identity 档拿不到 RuntimeId（provider 给空序），降级为存活校验',
    'win32.hwnd_unreadable': 'Win32 捷径读窗口句柄失败（句柄已销毁或不是窗口），退回 UIA 口径',
    'win32.rect_mismatch': 'Win32 窗口矩形与 UIA 矩形不一致（DPI 上下文或遮罩状态异常），已按 UIA 采信并打标',
}

_LOCK = threading.Lock()
_COUNTS: dict[str, int] = {}


def record(reason: str) -> None:
    """记一笔降级。键应在 :data:`REASONS` 里；未知键也记（不抛），但门禁会红。"""
    try:
        with _LOCK:
            _COUNTS[reason] = _COUNTS.get(reason, 0) + 1
    except Exception:                      # noqa: BLE001  计数不许打断自动化
        pass


def counters() -> dict:
    """当前计数快照（拷贝，改它不影响内部状态）。"""
    with _LOCK:
        return dict(_COUNTS)


def total() -> int:
    """所有降级次数之和。为 0 表示这一段业务全程走的是快路。"""
    with _LOCK:
        return sum(_COUNTS.values())


def reset() -> None:
    """清零。测试与长跑业务分段统计时用。"""
    with _LOCK:
        _COUNTS.clear()


def describe(reason: str) -> str:
    """把键翻译成人话；未登记的键返回一句带「未登记」的说明，方便直接贴进报告。"""
    text = REASONS.get(reason)
    if text is None:
        return '未登记的降级键：%r（记得补进 diag.REASONS）' % (reason,)
    return text
