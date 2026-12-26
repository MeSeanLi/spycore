r"""同进程交替 A/B：把老包和 spycore 装进同一个解释器，逐次交替采样。

为什么需要这一件
----------------
`api_ab.py` 是跨进程跑的（新栈一个进程、老包一个进程、各自独立跑 60 次）。
那样比出来的数会掺进两件与库无关的东西：

1. **COM 套间类型**：两个包各自 `CoInitializeEx` 的套间不一定一样，跨套间
   调用要过代理，同一个 provider 调用的成本能差 20~40%。
2. **进程漂移**：跑完一边再跑另一边，中间隔了秒级，机器负载、目标窗口重绘、
   缓存热度全都变了。

实测证据：`from_point` 跨进程比出 1.32×（新栈慢），同进程逐次交替只有 0.98×；
`clickable` 跨进程 1.23×，同进程 1.01×。差的这部分就是上面两条噪声，不是封装成本
（`Element` 空包构造 0.0007 ms、`element_from_point` 相对裸 COM 只多 0.08 ms）。

所以口径分工是：
- **跨进程 `api_ab.py`**：贴近真实使用（用户就是各自 import 各自跑），看趋势。
- **同进程本件**：剥掉套间/进程噪声，看「同一个 provider 调用，我们比老包多花多少」。
  这一件的结论才用来判定「有没有短板」。

采样方式
--------
每个场景预热 10 次（把 provider 冷路径走掉），然后 N 轮，每轮内 new/old **逐次交替**
采样 `--iters` 次，取每轮中位，再取轮中位的中位。交替是为了让机器漂移同时落在两边，
取中位是为了不让个别 GC/重绘尖峰主导结论。

**2026-12-27 起加了三件抗负载的东西**（起因：本机 20 次采样中位忙率 55.5%，
只有 1 次低于 30%，"等空载"这个前提在这台 4 核机器上不成立）：

1. **每轮翻转顺序**（偶数轮 new 先、奇数轮 old 先）。只按一种顺序跑，"谁先跑"会决定
   谁吃缓存冷启动与瞬时抢占。`--no-flip` 可关掉，用来验证翻转本身没引入偏差。
2. **每轮记录环境忙率**（`GetSystemTimes` 前后快照）。窗口短到量不出忙率时记 `None`
   并显示"窗口过短"，不假装 0%（给 0 会读成"机器完全空闲"，是最误导的一种数）。
3. **判级只看比值**：绝对值受环境支配，只有同一采样窗口内交替出来的比值能回答
   "我们比老包多花多少"。同时打印比值 p25~p75，跨度 >0.30 的直接判"不可判"。

反例（本轮真实踩到）：3 轮 × 8 次时 `name` 报 1.23x，看着像短板；加到 15 轮 × 40 次
就是 1.01x（p25~p75 0.96~1.13）。轮次不够的"落后"结论基本都是假的。

覆盖范围
--------
两档，都是「同一件事」的严格对等：

* **探针类**：`from_point` / `focused` / `clickable` / `same`（0.2.13 起）。
* **常用读取类**（0.2.17 起加）：`children`（子级，不预取属性）、`children16`
  （子级 + 16 个属性）、`rect` / `name` / `control_type`，以及 `find_first_name`
  （两边都从句柄重取窗口后按名字找，**老包用 `Exists(0)` 逼出真搜**——它那个
  `Control(Name=)` 是惰性构造，不逼就只会量到 1.3 µs 的对象创建）。
  `find_first_name` 要求靶窗里能探到一个非空名字，探不到就跳过并在结果里标 `skipped`。

`find_all` 没有对等件：老包 2.0.29 的 `Control` / `WindowControl` 上 `dir()` 里
没有任何 `Find*` 方法，「找全部」当时只能自己递归 `GetChildren`。

用法
----
    # 默认靶窗「资源监视器」，6 轮 × 30 次
    python bench\api_ab_sameproc.py

    # 换靶窗、加轮次、只跑两项
    python bench\api_ab_sameproc.py --title "无标题 - 记事本" --rounds 10 --only same,focused

    # 落 JSON 便于存档对比
    python bench\api_ab_sameproc.py --out D:\DoubaoOut\ab_sameproc.json

前置
----
1. 一个解释器里**同时**能 import `uiautomation`（老包）和 `spycore`。推荐专门建一个：
   `python -m venv D:\DoubaoOut\venv-ab2` →
   `pip install uiautomation==2.0.29` → 用 `PYTHONPATH=<源码根>` 让 spycore 走源码树
   （这样测的是当前改动，不是已发布的轮子）。
2. 靶窗开着。默认按「类名+标题」找资源监视器（`WdcWindow`），找不到就退回按标题找
   任意顶层窗口。
3. 机器空载。多 AI 并发跑测试时同一次调用会慢 3 倍，数字不能当基线。
"""

import argparse
import ctypes
import json
import statistics
import sys
import time
from ctypes import wintypes

import uiautomation as old
from spycore.uiapp import quick

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32


def _ft(ft):
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


def system_times():
    """(idle, kernel, user) 三个 64 位计数器；kernel 已含 idle。"""
    idle, kern, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    if not k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
        raise ctypes.WinError()
    return _ft(idle), _ft(kern), _ft(user)


def busy_pct(t0, t1):
    """两个 GetSystemTimes 快照之间的全系统忙率（%）。

    ``GetSystemTimes`` 的粒度约 15.6 ms：一轮只有一两次微小调用（几十 µs）时，
    两个快照可能完全相同，delta 全为 0。那种窗口量不出忙率，返回 ``None``——
    给 0.0 会假装成"机器完全空闲"，是最误导的一种数。
    """
    (i0, k0, u0), (i1, k1, u1) = t0, t1
    total = (k1 - k0) + (u1 - u0)
    if total <= 0:
        return None
    return 100.0 * (total - (i1 - i0)) / total


class RECT(ctypes.Structure):
    _fields_ = [
        ('left', ctypes.c_long),
        ('top', ctypes.c_long),
        ('right', ctypes.c_long),
        ('bottom', ctypes.c_long),
    ]


def window_rect(hwnd):
    r = RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    return r


def timed(fn):
    t = time.perf_counter()
    fn()
    return (time.perf_counter() - t) * 1000.0


#: 老包 Control 上读过就是一次 COM 往返的属性（与 spycore 的 16 项缓存属性对齐）
OLD_ATTRS = ('Name', 'ControlType', 'ClassName', 'AutomationId', 'BoundingRectangle',
             'ProcessId', 'IsEnabled', 'IsOffscreen', 'HasKeyboardFocus',
             'IsKeyboardFocusable', 'HelpText', 'ItemStatus', 'LocalizedControlType',
             'AcceleratorKey', 'AccessKey', 'FrameworkId')


def old_kids16(ctrl):
    """老包的「拿子级 + 读完 16 个属性」——spycore ``children(cached=True)`` 的对等件。"""
    kids = ctrl.GetChildren()
    for kid in kids:
        for name in OLD_ATTRS:
            getattr(kid, name)
    return kids


def old_find_first(hwnd, name):
    """老包的「按名字找第一个」——**逼到真搜**，否则计时是在量惰性构造。

    ``Control(Name=)`` 只建对象；``Exists(0)`` 才触发 ``Refind`` → ``FindControl``
    逐节点比对。返回命中的 Control 或 None，与 spycore 的 ``find_first`` 同义。
    """
    ctrl = old.ControlFromHandle(hwnd).Control(Name=name)
    return ctrl if ctrl.Exists(0) else None


def find_target(title):
    """先按资源监视器的类名找（它最稳），再退回按标题找任意顶层窗口。"""
    for cls in ('WdcWindow', None):
        hwnd = u32.FindWindowW(cls, title)
        if hwnd:
            return hwnd
    return 0


def _quartiles(values):
    """返回 (p25, 中位, p75)；空表给 0。"""
    if not values:
        return 0.0, 0.0, 0.0
    s = sorted(values)
    n = len(s)
    return s[n // 4], statistics.median(s), s[min(n - 1, 3 * n // 4)]


def _pearson(xs, ys):
    """负载与比值之间的皮尔逊相关；样本不足或方差为 0 时给 None。"""
    n = len(xs)
    if n < 4:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / (sxx * syy) ** 0.5


def compare(name, fn_new, fn_old, iters, rounds, flip=True):
    """一个场景的交替 A/B。

    抗负载的三件事：
    1. **每轮翻转顺序**（偶数轮 new 先、奇数轮 old 先）：谁先跑谁吃缓存冷启动与瞬时抢占，
       只按一种顺序跑，快慢会被"谁是第一个"决定。
    2. **每轮记录全系统忙率**：机器降不到空载时，至少能说明这批数字是在多忙的机器上量的，
       并检查比值是否随忙率漂移（漂移大就等于结论没成立）。
    3. **判级看比值不看绝对值**：两侧在同一次采样窗口里交替，环境噪声同时落在两边，
       比值才是"我们比老包多花多少"。
    """
    for _ in range(10):
        fn_new()
        fn_old()
    per_round = []
    for r in range(rounds):
        ns, os_ = [], []
        t0 = system_times()
        new_first = (not flip) or (r % 2 == 0)
        for _ in range(iters):
            if new_first:
                ns.append(timed(fn_new))
                os_.append(timed(fn_old))
            else:
                os_.append(timed(fn_old))
                ns.append(timed(fn_new))
        t1 = system_times()
        per_round.append((statistics.median(ns), statistics.median(os_), busy_pct(t0, t1)))

    new = statistics.median(x[0] for x in per_round)
    ole = statistics.median(x[1] for x in per_round)
    ratios = [a / b for a, b, _ in per_round if b > 0]
    loads = [ld for _, _, ld in per_round if ld is not None]
    r25, rmid, r75 = _quartiles(ratios)
    lmid = statistics.median(loads) if loads else None
    corr = _pearson(loads, [ratios[i] for i, (_, _, ld) in enumerate(per_round) if ld is not None])
    drift = max(abs(a - b) for a, b, _ in per_round) / max(new, ole) * 100.0
    print(
        f'{name:15s} new {new:7.4f} ms | old {ole:7.4f} ms | new/old {new / ole:5.2f}x'
        f' | 比值 p25~p75 {r25:5.2f}~{r75:5.2f}x'
        f' | 环境忙率中位 ' + ('窗口过短' if lmid is None else f'{lmid:4.1f}%')
        + f' | 轮间最大漂移 {drift:4.1f}%'
        + (f' | 负载相关 r={corr:+.2f}' if corr is not None else '')
    )
    return {
        'new_ms': round(new, 4),
        'old_ms': round(ole, 4),
        'ratio': round(new / ole, 3),
        'ratio_p25': round(r25, 3),
        'ratio_p75': round(r75, 3),
        'ratio_spread': round(r75 - r25, 3),
        'round_drift_pct': round(drift, 1),
        'load_pct_median': None if lmid is None else round(lmid, 1),
        'load_ratio_corr': None if corr is None else round(corr, 2),
        'rounds': [[round(a, 4), round(b, 4), None if ld is None else round(ld, 1)]
                   for a, b, ld in per_round],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description='同进程交替 A/B（老包 vs spycore）')
    ap.add_argument('--title', default='资源监视器', help='靶窗标题')
    ap.add_argument('--iters', type=int, default=30, help='每轮交替采样次数')
    ap.add_argument('--rounds', type=int, default=6, help='轮数')
    ap.add_argument('--only', default='', help='只跑这些场景，逗号分隔')
    ap.add_argument('--out', default='', help='结果 JSON 落盘路径')
    ap.add_argument('--no-flip', action='store_true',
                    help='不让顺序轮换（默认每轮翻转 new/old 先后）')
    ap.add_argument('--priority', default='high', choices=['normal', 'high'],
                    help='bench 进程自身的优先级，默认 high：本机常驻负载抢 CPU 时别把自己饿死')
    args = ap.parse_args(argv)

    prio_set = 'normal'
    if args.priority == 'high':
        HIGH_PRIORITY_CLASS = 0x00000080
        # 必须显式声明 argtypes/restype：GetCurrentProcess 返回伪句柄 -1，
        # 不声明就会被截成 32 位 int，SetPriorityClass 直接拒（本轮实测就是栽在这）。
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k32.SetPriorityClass.restype = wintypes.BOOL
        if k32.SetPriorityClass(k32.GetCurrentProcess(), HIGH_PRIORITY_CLASS):
            prio_set = 'high'
        else:
            print('SetPriorityClass 失败，按 normal 跑', file=sys.stderr)

    hwnd = find_target(args.title)
    if not hwnd:
        print(f'找不到标题为「{args.title}」的窗口，先把它打开', file=sys.stderr)
        return 2

    r = window_rect(hwnd)
    cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    print(f'靶窗 hwnd={hwnd} rect=({r.left},{r.top},{r.right},{r.bottom}) 取点=({cx},{cy})')

    with quick.com_apartment():
        new_win = quick.element_from_handle(hwnd)
        old_win = old.ControlFromHandle(hwnd)
        if new_win is None or old_win is None:
            print('靶窗拿不到 Element，退出', file=sys.stderr)
            return 2
        new_twin = quick.element_from_handle(hwnd)   # 同窗口的另一个实例，供 same 用

        table = {
            'from_point': (
                lambda: quick.element_from_point(cx, cy),
                lambda: old.ControlFromPoint(cx, cy),
            ),
            'focused': (
                lambda: quick.focused_element(),
                lambda: old.GetFocusedControl(),
            ),
            'clickable': (
                lambda: new_win.clickable_point(),
                lambda: old_win.GetClickablePoint(),
            ),
            'same': (
                lambda: new_win.same(new_twin),
                lambda: old.ControlsAreSame(old_win, old_win),
            ),
            # --- 常用读取类（0.2.17 起）---
            # 对等口径：都是「拿子级、不预取属性」。cached=True 那条路（FindAllBuildCache）
            # 是「顺便把 16 个属性一次带回来」，只能跟老包的「GetChildren + 逐个读 16 属性」比。
            'children': (
                lambda: new_win.children(),
                lambda: old_win.GetChildren(),
            ),
            'children16': (
                lambda: new_win.children(cached=True),
                lambda: old_kids16(old_win),
            ),
            'rect': (
                lambda: new_win.rect,
                lambda: old_win.BoundingRectangle,
            ),
            'name': (
                lambda: new_win.name,
                lambda: old_win.Name,
            ),
            'control_type': (
                lambda: new_win.control_type,
                lambda: old_win.ControlType,
            ),
        }

        # 按名字找：先探一个真名字（探不到就跳过这两项，不编）
        probe = ''
        try:
            for kid in new_win.children(cached=False):
                if (kid.name or '').strip():
                    probe = kid.name
                    break
        except Exception:                     # noqa: BLE001  探不到就当没有
            probe = ''
        if probe:
            # 老包 `Control(Name=)` 只是**惰性构造**，当场不搜索（实测 1.3 µs）：
            # 真正的搜索发生在第一次碰 `Element` / `.Exists()` / 读属性时（`Refind`）。
            # 直接拿它计时会得出「老包快 5 倍」的假结论，所以两侧都逼到「真的找到了」。
            table['find_first_name'] = (
                lambda: quick.element_from_handle(hwnd).find_first(name=probe),
                lambda: old_find_first(hwnd, probe),
            )
        # find_all：老包 2.0.29 的 Control/WindowControl 没有 Find* 方法
        # （`dir()` 实测为空），「找全部」在当时只能自己递归 GetChildren，没有对等件，
        # 因此不放进 A/B 表，只在 README 里单列 spycore 的 find_all 表现。
        only = {s.strip() for s in args.only.split(',') if s.strip()}
        picked = [k for k in table if not only or k in only]

        print('\n--- 同进程交替（数值越小越好）---')
        result = {
            'kind': 'sameproc',
            'target': {'title': args.title, 'hwnd': hwnd,
                       'rect': [r.left, r.top, r.right, r.bottom], 'point': [cx, cy]},
            'iters': args.iters,
            'rounds': args.rounds,
            'order_flip': not args.no_flip,
            'priority': prio_set,
            'scenario': {},
        }
        result['probe_name'] = probe
        for name in picked:
            if name not in table:
                print(f'{name:14s} skipped（靶窗里探不到用于该场景的名字）')
                result['scenario'][name] = {'skipped': '靶窗里探不到非空名字'}
                continue
            fn_new, fn_old = table[name]
            result['scenario'][name] = compare(
                name, fn_new, fn_old, args.iters, args.rounds, flip=not args.no_flip
            )

        print('\n--- 判级（只看比值；本机降不到空载，绝对值不当基线）---')
        buckets = {'领先': [], '持平': [], '落后': [], '不可判': []}
        for name, sc in result['scenario'].items():
            if 'ratio' not in sc:
                continue
            if sc['ratio_spread'] > 0.30:
                buckets['不可判'].append(f'{name}({sc["ratio"]:.2f}x, p25~p75 跨 {sc["ratio_spread"]:.2f})')
            elif sc['ratio'] <= 0.90:
                buckets['领先'].append(f'{name}({sc["ratio"]:.2f}x)')
            elif sc['ratio'] <= 1.10:
                buckets['持平'].append(f'{name}({sc["ratio"]:.2f}x)')
            else:
                buckets['落后'].append(f'{name}({sc["ratio"]:.2f}x)')
        for key, items in buckets.items():
            print(f'  {key}: ' + ('、'.join(items) if items else '—'))
        result['verdict'] = {k: v for k, v in buckets.items()}

    if args.out:
        with open(args.out, 'w', encoding='utf-8', newline='\n') as fp:
            json.dump(result, fp, ensure_ascii=False, indent=2)
        print(f'JSON -> {args.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
