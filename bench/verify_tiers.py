"""三档校验的真实代价：同一靶窗、同一按钮、**每轮打乱顺序**交替执行。

为什么打乱顺序：第一版按 none→alive→identity 固定顺序轮转，测出来 none 的中位
比另外两档低 0.23 ms —— 那是「每轮第一次调用吃到的调度红利」，不是档位成本。
每轮随机排列、按同轮内求差（paired），位置效应就抵掉了。

口径：每档 300 次；先 warmup 20 轮不进统计。缓存树元素与实时元素分开量 ——
前者是 GCS 建树之后的常态（RuntimeId 指纹本地白拿），后者是最坏情形。

用法（先起 ``bench/action_target.ps1``）::

    python bench/verify_tiers.py
"""

from __future__ import annotations

import random
import statistics
import time

from spycore.uiapp import actions, diag, quick

TARGET = 'spycore-action-target'
MODES = ('none', 'alive', 'identity')
ROUNDS = 300
WARMUP = 20


def percentile(values, q: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return ordered[index]


def run(btn, *, label: str) -> None:
    order = list(MODES)
    rng = random.Random(20261228)
    for _ in range(WARMUP):
        rng.shuffle(order)
        for mode in order:
            actions.click(btn, verify=mode)

    samples: dict[str, list[float]] = {m: [] for m in MODES}
    paired: dict[str, list[float]] = {m: [] for m in ('alive', 'identity')}
    paths: dict[str, str] = {}
    for _ in range(ROUNDS):
        rng.shuffle(order)
        costs: dict[str, float] = {}
        for mode in order:
            started = time.perf_counter()
            paths[mode] = actions.click(btn, verify=mode)
            costs[mode] = (time.perf_counter() - started) * 1000.0
            samples[mode].append(costs[mode])
        for mode in paired:
            paired[mode].append(costs[mode] - costs['none'])

    print(f'--- {label}')
    print(f'{"档位":<10}{"中位 ms":>10}{"p25":>9}{"p75":>9}{"路径":>18}')
    for mode in MODES:
        got = samples[mode]
        print(f'{mode:<10}{statistics.median(got):>10.3f}{percentile(got, 0.25):>9.3f}'
              f'{percentile(got, 0.75):>9.3f}{paths[mode]:>18}')
    base = statistics.median(samples['none'])
    print('同轮配对差值（相对 none）：')
    for mode in ('alive', 'identity'):
        got = paired[mode]
        med = statistics.median(got)
        print(f'{mode:<10}+{med:.3f} ms  [{percentile(got, 0.25):+.3f}~'
              f'{percentile(got, 0.75):+.3f}]  （占 none {base:.3f} ms 的 {med / base:+.0%}）')


def main() -> int:
    win = quick.window(TARGET)
    if win is None:
        print(f'靶窗 {TARGET} 不在，先跑 bench/action_target.ps1')
        return 2
    cases = (
        (True, '缓存树元素（find_first(cached=True)，建树后的常态）'),
        (False, '实时元素（find_first(cached=False)，最坏情形）'),
    )
    for cached, label in cases:
        btn = win.find_first(automation_id='BTN', cached=cached)
        if btn is None:
            print('靶窗里找不到 BTN')
            return 2
        diag.reset()
        run(btn, label=label)
        print('diag:', diag.counters() or '（无降级记录）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
