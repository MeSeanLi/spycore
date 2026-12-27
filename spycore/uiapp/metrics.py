"""轻量计数与计时。

分批口径固定三项，别混在一起看：``enumerate``（找到元素）、``read``（取属性值）、
``render``（画到界面）。混着算就会得出「缓存反而更慢」那种自欺欺人的结论——
上一轮踩过这个坑，计数口径必须从代码结构上强制分开。
"""

from __future__ import annotations

#: 内部模块：只给库内计时用，不对外承诺。
#: 显式空元组 = 内部模块，不算公开面，也不承诺任何名字。
__all__ = ()

import time
from contextlib import contextmanager

def now_ms() -> float:
    return time.perf_counter() * 1000.0

class Metrics:
    """一次操作内的计时与计数累加器。非线程安全，只在一个线程里用。"""

    __slots__ = ('timings', 'counters', 'marks')

    def __init__(self) -> None:
        self.timings: dict[str, float] = {}
        self.counters: dict[str, int] = {}
        self.marks: list[tuple[float, str]] = []

    # ---------------------------------------------------------------- 记录

    def add_ms(self, name: str, ms: float) -> None:
        self.timings[name] = self.timings.get(name, 0.0) + ms

    def add(self, name: str, n: int = 1) -> None:
        self.counters[name] = self.counters.get(name, 0) + n

    def mark(self, label: str) -> None:
        """打一个时间点，事后看阶段边界。"""
        self.marks.append((now_ms(), label))

    @contextmanager
    def span(self, name: str):
        start = now_ms()
        try:
            yield
        finally:
            self.add_ms(name, now_ms() - start)

    # ---------------------------------------------------------------- 读回

    def ms(self, name: str) -> float:
        return self.timings.get(name, 0.0)

    def count(self, name: str) -> int:
        return self.counters.get(name, 0)

    def per_item(self, timing_name: str, counter_name: str) -> float:
        """单元素平均耗时（ms）。分母为 0 时返回 0，别返回 inf 把报表搞脏。"""
        n = self.count(counter_name)
        return self.ms(timing_name) / n if n else 0.0

    def lines(self) -> list[str]:
        out = [f'{k:<24}{v:10.1f} ms' for k, v in sorted(self.timings.items())]
        out += [f'{k:<24}{v:10d}' for k, v in sorted(self.counters.items())]
        if self.marks:
            base = self.marks[0][0]
            out.append('--- 阶段标记 ---')
            out += [f'{label:<24}{ts - base:10.1f} ms' for ts, label in self.marks]
        return out

    def report(self) -> str:
        return '\n'.join(self.lines())

    def __repr__(self) -> str:
        return f'Metrics(timings={len(self.timings)}, counters={len(self.counters)})'
