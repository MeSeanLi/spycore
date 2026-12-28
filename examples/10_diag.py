"""示例 10：降级自暴露——快路没走成时，库会自己留下痕迹。

跑法：
    python examples\\10_diag.py

为什么这个示例值得单独存在：UIA 里的快路（96 DPI 免钉上下文、句柄反查、
一次 Descendants 探候选、模式动作、类型库落盘缓存）失效时**不抛异常**，
表现只是变慢或结果略差。`diag` 把这些「退到兜底路」的时刻记下来，
让你不必靠猜。
"""
from __future__ import annotations

from spycore.uiapp import diag, quick


def main() -> int:
    diag.reset()                     # 只看这一段
    quick.warmup()                   # 第一次绑定：类型库缓存若冷，这里会记一笔

    counts = diag.counters()
    print('这一段共记下 %d 次降级：' % diag.total())
    for reason, n in sorted(counts.items()):
        print('  %-32s %3d 次  %s' % (reason, n, diag.describe(reason)))

    if not counts:
        print('  一次都没有——这段全程走的是快路。')

    # 未登记的键不会打断你，但会明确告诉你「该补登记」
    print('未登记键的说明：', diag.describe('nobody.registered.this'))
    print('OK')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
