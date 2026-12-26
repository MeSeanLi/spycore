# -*- coding: utf-8 -*-
"""事件订阅基准：注册成本、投递延迟、吞吐、不泵消息的后果。

老包 ``uiautomation 2.0.29`` 全量源码里 ``EventHandler`` 出现 0 次 —— 这一项
没有可比对象，所以只给本层的绝对值，并给两组「老包只能这么干」的对照：
轮询一次的往返成本 vs 事件等待的成本。

口径：
- 每项跑 ``--rounds`` 轮，取轮中位；
- 机器是否空载会影响绝对值，跨机器比没意义；
- 焦点事件是**全局**订阅（UIA 只有桌面级入口），注册本身很贵，见输出。

用法：
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe bench\\events_probe.py --out D:\\DoubaoOut\\events_probe.json
"""
from __future__ import annotations

import argparse
import ctypes
import json
import statistics
import sys
import threading
import time
from ctypes import wintypes

sys.path.insert(0, r'D:\ControlCatcher')

from spycore.uiapp import actions, events, quick          # noqa: E402
from spycore.uiapp.runtime import thread_runtime           # noqa: E402

TARGET_TITLE = 'spycore-action-target'

user32 = ctypes.WinDLL('user32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)


def _hwnd(title=TARGET_TITLE):
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, extra):
        n = user32.GetWindowTextLengthW(hwnd)
        if not n:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if buf.value == title:
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(cb, 0)
    if not found:
        raise SystemExit(f'找不到靶窗 {title}（先跑 bench\\action_target.ps1）')
    return found[0]


def _med(values):
    return round(statistics.median(values), 2) if values else None


def measure_register(rounds):
    """四种订阅各自的注册/退订成本（毫秒）。"""
    hwnd = _hwnd()
    out = {}
    plan = [
        ('focus_global', 'FocusChanged', None),
        ('invoke_window', 'Invoke', hwnd),
        ('structure_window', 'StructureChanged', hwnd),
        ('property_window', 'AutomationPropertyChanged', hwnd),
    ]
    bus = events.EventBus()
    try:
        for label, event, target in plan:
            add, drop = [], []
            for _ in range(rounds):
                kw = {'properties': ['name']} if label.startswith('property') else {}
                t0 = time.perf_counter()
                sub = bus.listen(event, target, **kw)
                add.append((time.perf_counter() - t0) * 1000)
                t0 = time.perf_counter()
                sub.close()
                drop.append((time.perf_counter() - t0) * 1000)
            out[label] = {'add_ms': _med(add), 'remove_ms': _med(drop)}
    finally:
        bus.close()
    return out


def measure_latency(rounds):
    """聚焦到事件入队的延迟。同一元素重复聚焦不会发事件，所以两个控件交替。"""
    hwnd = _hwnd()
    latencies = []
    bus = events.EventBus()
    try:
        sub = bus.listen('FocusChanged')
        try:
            with quick.com_apartment():
                win = quick.element_from_handle(hwnd)
                btn = win.find_first(automation_id='BTN')
                edt = win.find_first(automation_id='EDT')
                targets = [btn, edt]
                attempt = 0
                while len(latencies) < rounds and attempt < rounds * 4:
                    deadline = time.monotonic() + 3
                    sub.drain()
                    t0 = time.perf_counter()
                    actions._focus(targets[attempt % 2])
                    ev = None
                    while time.monotonic() < deadline:
                        ev = sub.get(timeout=0.2)
                        if ev is not None:
                            break
                    if ev is not None:
                        latencies.append((time.perf_counter() - t0) * 1000)
                    attempt += 1
                    time.sleep(0.05)
        finally:
            sub.close()
    finally:
        bus.close()
    return {'latency_ms': _med(latencies), 'samples': len(latencies),
            'attempts': attempt}


def measure_throughput(rounds=10):
    """连发 N 次焦点变化，看收到几条 —— 用来看 UIA 的**事件合并**。

    UIA 不保证一次变化一条事件：连发时只投最后几次（实测见
    ``D:\\DoubaoOut\\events_probe.json``）。所以要「每次变化都算数」的地方，
    判断依据别放在事件计数上。
    """
    hwnd = _hwnd()
    bus = events.EventBus()
    try:
        with quick.com_apartment():
            win = quick.element_from_handle(hwnd)
            btn = win.find_first(automation_id='BTN')
            edt = win.find_first(automation_id='EDT')
            targets = [btn, edt]
            sub = bus.listen('FocusChanged')
            try:
                sub.drain()
                before = sub.received
                actions._focus(edt)
                time.sleep(0.05)
                sub.drain()
                before = sub.received
                t0 = time.perf_counter()
                for i in range(rounds):
                    actions._focus(targets[(i + 1) % 2])
                focus_ms = (time.perf_counter() - t0) * 1000
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    time.sleep(0.05)
                got = sub.received - before
            finally:
                sub.close()
        return {'asked': rounds, 'received': got,
                'focus_burst_ms': round(focus_ms, 1)}
    finally:
        bus.close()


def measure_polling_baseline():
    """老包只能这么干：轮询一次 Name 读取代价（本层口径，等价对比用）。"""
    hwnd = _hwnd()
    samples = []
    with quick.com_apartment():
        win = quick.element_from_handle(hwnd)
        btn = win.find_first(automation_id='BTN')
        for _ in range(50):
            t0 = time.perf_counter()
            btn.name
            samples.append((time.perf_counter() - t0) * 1000)
    return {'poll_once_ms': _med(samples)}


def measure_no_pump():
    """反面证据：只挂钩不泵消息，事件数为 0。

    自己起一条线程：建 STA、挂焦点 handler、然后**睡**（不泵消息）。
    期间在别处切焦点，看 handler 有没有被调用。
    """
    hwnd = _hwnd()
    hits = []
    ready = threading.Event()
    stop = threading.Event()

    class Sink:
        def __init__(self, uia_mod):
            from comtypes import COMObject

            class H(COMObject):
                _com_interfaces_ = [uia_mod.IUIAutomationFocusChangedEventHandler]

                def HandleFocusChangedEvent(self, sender):
                    hits.append(time.perf_counter())

            self.handler = H()

    def idle_thread():
        import comtypes
        comtypes.CoInitialize()
        rt = thread_runtime()
        import comtypes.gen.UIAutomationClient as m
        sink = Sink(m)
        rt.uia.AddFocusChangedEventHandler(None, sink.handler)
        ready.set()
        stop.wait(6.0)              # 睡觉：没有 GetMessage / PeekMessage
        rt.uia.RemoveAllEventHandlers()
        comtypes.CoUninitialize()

    t = threading.Thread(target=idle_thread, name='no-pump', daemon=True)
    t.start()
    ready.wait(5)
    with quick.com_apartment():
        win = quick.element_from_handle(hwnd)
        btn = win.find_first(automation_id='BTN')
        edt = win.find_first(automation_id='EDT')
        for i in range(4):
            actions._focus(btn if i % 2 == 0 else edt)
            time.sleep(0.2)
    stop.set()
    t.join(6)
    return {'no_pump_events': len(hits)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--out', default=r'D:\DoubaoOut\events_probe.json')
    args = parser.parse_args()

    report = {
        'when': time.strftime('%Y-%m-%d %H:%M:%S'),
        'rounds': args.rounds,
        'items': {},
    }
    print('注册成本 ...', flush=True)
    report['items']['register'] = measure_register(args.rounds)
    print('投递延迟 ...', flush=True)
    report['items']['latency'] = measure_latency(max(args.rounds, 3))
    print('吞吐 ...', flush=True)
    report['items']['throughput'] = measure_throughput()
    print('轮询基线 ...', flush=True)
    report['items']['polling'] = measure_polling_baseline()
    print('不泵消息 ...', flush=True)
    report['items']['no_pump'] = measure_no_pump()

    text = json.dumps(report, ensure_ascii=False, indent=2)
    with open(args.out, 'w', encoding='utf-8') as handle:
        handle.write(text)
    print(text)
    print('已写入', args.out)


if __name__ == '__main__':
    main()
