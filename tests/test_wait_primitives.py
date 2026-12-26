# -*- coding: utf-8 -*-
"""等待原语：先判一次、按剩余预算睡、等不到抛 UiaTimeout。

单测一律注入假时钟，不真睡 —— 真睡的测试在 CI 上只会贡献抖动。
"""
import time
import unittest
from unittest import mock

from spycore.uiapp import wait as W
from spycore.uiapp.errors import UiaAccessDenied, UiaStale, UiaTimeout


class FakeClock:
    """推进式假时钟；记录每次睡眠的时长。"""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(round(seconds, 6))
        self.now += seconds


class Stub:
    def __init__(self, raw='raw'):
        self.raw = raw


class WaitUntilTests(unittest.TestCase):
    def test_returns_predicate_value_not_true(self):
        clk = FakeClock()
        got = W.wait_until(lambda: 'elem', timeout=1, interval=0.1,
                           clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(got, 'elem')
        self.assertEqual(clk.sleeps, [])          # 第一次就成立，不该睡

    def test_polls_until_true(self):
        clk = FakeClock()
        state = {'n': 0}

        def pred():
            state['n'] += 1
            return state['n'] >= 3

        W.wait_until(pred, timeout=1, interval=0.1, clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(state['n'], 3)
        self.assertEqual(clk.sleeps, [0.1, 0.1])

    def test_raises_timeout_when_never_true(self):
        clk = FakeClock()
        with self.assertRaises(UiaTimeout):
            W.wait_until(lambda: False, timeout=0.25, interval=0.1,
                         clock=clk.clock, sleep=clk.sleep)
        # 预算耗尽即停：0.1 + 0.1 + 0.05，不会多睡
        self.assertAlmostEqual(sum(clk.sleeps), 0.25, places=6)

    def test_zero_timeout_evaluates_once(self):
        clk = FakeClock()
        calls = []
        with self.assertRaises(UiaTimeout):
            W.wait_until(lambda: calls.append(1), timeout=0, interval=0.1,
                         clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(len(calls), 1)
        self.assertEqual(clk.sleeps, [])

    def test_interval_larger_than_budget_is_capped(self):
        clk = FakeClock()
        with self.assertRaises(UiaTimeout):
            W.wait_until(lambda: False, timeout=0.3, interval=5,
                         clock=clk.clock, sleep=clk.sleep)
        self.assertAlmostEqual(sum(clk.sleeps), 0.3, places=6)

    def test_predicate_exception_propagates(self):
        clk = FakeClock()
        with self.assertRaises(UiaStale):
            W.wait_until(lambda: (_ for _ in ()).throw(UiaStale('掉了')),
                         timeout=1, interval=0.1, clock=clk.clock, sleep=clk.sleep)


class AliveTests(unittest.TestCase):
    def test_alive_when_read_succeeds(self):
        with mock.patch.object(W, 'live_value', return_value=50000):
            self.assertTrue(W._alive(Stub()))

    def test_alive_when_value_is_zero(self):
        # 读到 0 也是活着：判据是「没抛失效」，不是「读到非零」。
        with mock.patch.object(W, 'live_value', return_value=0):
            self.assertTrue(W._alive(Stub()))

    def test_stale_means_dead(self):
        with mock.patch.object(W, 'live_value', side_effect=UiaStale('x')):
            self.assertFalse(W._alive(Stub()))

    def test_other_errors_are_not_death(self):
        # 权限类错误必须往上抛：当成「不存在」会触发上层重建整棵树。
        with mock.patch.object(W, 'live_value', side_effect=UiaAccessDenied('x')):
            with self.assertRaises(UiaAccessDenied):
                W._alive(Stub())

    def test_waits_for_stale_then_alive(self):
        clk = FakeClock()
        seq = [UiaStale('死了'), UiaStale('死了'), 50000]

        def fake(raw, pid):
            item = seq.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item

        with mock.patch.object(W, 'live_value', side_effect=fake):
            got = W.wait_exists(Stub(), timeout=1, interval=0.1,
                                clock=clk.clock, sleep=clk.sleep)
        self.assertIsInstance(got, Stub)
        self.assertEqual(clk.sleeps, [0.1, 0.1])

    def test_wait_gone(self):
        clk = FakeClock()
        with mock.patch.object(W, 'live_value', side_effect=UiaStale('掉了')):
            self.assertTrue(W.wait_gone(Stub(), timeout=0.5, interval=0.1,
                                        clock=clk.clock, sleep=clk.sleep))

    def test_wait_gone_times_out_when_still_alive(self):
        clk = FakeClock()
        with mock.patch.object(W, 'live_value', return_value=50000):
            with self.assertRaises(UiaTimeout):
                W.wait_gone(Stub(), timeout=0.2, interval=0.1,
                            clock=clk.clock, sleep=clk.sleep)


class ActionWaitTests(unittest.TestCase):
    """动作之后的等待：等一个便宜的事实，替代老包每个动作硬睡 0.5 s。"""

    def test_wait_change_returns_elapsed(self):
        clk = FakeClock()
        state = {'n': 0}

        def read():
            state['n'] += 1
            if state['n'] >= 3:
                clk.now += 0.0005          # 第三次读本身花了 0.5 ms
                return 'b'
            return 'a'

        elapsed = W.wait_change(read, 'a', timeout=1, interval=0.01,
                                clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(state['n'], 3)
        self.assertAlmostEqual(clk.sleeps[0], 0.01, places=6)
        self.assertAlmostEqual(elapsed, 0.0205, places=6)   # 两睡 + 最后一次读

    def test_wait_change_immediate_when_already_changed(self):
        clk = FakeClock()
        elapsed = W.wait_change(lambda: 'b', 'a', timeout=1, interval=0,
                                clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(clk.sleeps, [])   # interval=0 紧凑轮询：一次就中，不睡
        self.assertEqual(elapsed, 0.0)

    def test_wait_change_times_out(self):
        clk = FakeClock()
        with self.assertRaises(UiaTimeout) as ctx:
            W.wait_change(lambda: 'a', 'a', timeout=0.2, interval=0.1,
                          clock=clk.clock, sleep=clk.sleep, what="计数变成 3")
        self.assertIn('计数变成 3', str(ctx.exception))

    def test_wait_value_matches_str(self):
        clk = FakeClock()
        state = {'n': 0}

        def fake_get(el):
            state['n'] += 1
            return 'abc' if state['n'] >= 2 else ''

        with mock.patch.object(W, '_value', side_effect=fake_get):
            elapsed = W.wait_value(object(), 'abc', timeout=1, interval=0,
                                   clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(state['n'], 2)
        self.assertEqual(elapsed, 0.0)

    def test_wait_value_compares_as_text(self):
        # 调用方传数字 5 也要能等到 '5'：ValuePattern 读回来永远是字符串。
        with mock.patch.object(W, '_value', return_value='5'):
            W.wait_value(object(), 5, timeout=1, interval=0,
                         clock=time.monotonic, sleep=time.sleep)



class TimeoutDiagnostics(unittest.TestCase):
    """超时消息必须带实际耗时与轮询次数（0.2.11 的文档承诺，0.2.12 才兑现）。"""

    def test_message_carries_actual_elapsed_and_polls(self):
        clk = FakeClock()
        with self.assertRaises(UiaTimeout) as ctx:
            W.wait_until(lambda: False, timeout=0.1, interval=0.05,
                         clock=clk.clock, sleep=clk.sleep, what='计数+1')
        message = str(ctx.exception)
        self.assertIn('0.100', message)          # 实际等到的秒数
        self.assertIn('轮询 3 次', message)      # 0 / 0.05 / 0.10
        self.assertEqual(ctx.exception.polls, 3)
        self.assertAlmostEqual(ctx.exception.elapsed, 0.10, places=6)

    def test_zero_timeout_reports_single_poll(self):
        clk = FakeClock()
        with self.assertRaises(UiaTimeout) as ctx:
            W.wait_until(lambda: False, timeout=0, interval=0.1,
                         clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(ctx.exception.polls, 1)
        self.assertEqual(ctx.exception.elapsed, 0.0)

    def test_message_distinguishes_short_budget_from_slow_target(self):
        clk = FakeClock()
        with self.assertRaises(UiaTimeout) as ctx:
            W.wait_change(lambda: 'a', 'a', timeout=0.03, interval=0.01,
                          clock=clk.clock, sleep=clk.sleep, what='值变化')
        self.assertIn('预算 0.03s', str(ctx.exception))
        self.assertIn('实际等', str(ctx.exception))


class ZeroIntervalBackoff(unittest.TestCase):
    """interval=0 紧凑轮询：首命中不睡，轮空 50 次后退避，别把一个核打满。"""

    def test_no_sleep_before_threshold(self):
        self.assertEqual(W._pause(0, 1), 0.0)
        self.assertEqual(W._pause(0, W.ZERO_INTERVAL_BACKOFF_AFTER - 1), 0.0)

    def test_backs_off_then_caps(self):
        self.assertEqual(W._pause(0, W.ZERO_INTERVAL_BACKOFF_AFTER),
                         W.ZERO_INTERVAL_FIRST_SLEEP)
        self.assertEqual(W._pause(0, W.ZERO_INTERVAL_BACKOFF_AFTER * 4),
                         W.ZERO_INTERVAL_MAX_SLEEP)
        self.assertEqual(W._pause(0, 10 ** 6), W.ZERO_INTERVAL_MAX_SLEEP)

    def test_explicit_interval_is_respected(self):
        self.assertEqual(W._pause(0.02, 10 ** 6), 0.02)

    def test_backoff_only_starts_after_many_polls(self):
        clk = FakeClock()
        state = {'n': 0}

        def pred():
            state['n'] += 1
            return state['n'] >= 3

        W.wait_until(pred, timeout=1, interval=0, clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(clk.sleeps, [0.0, 0.0])   # 前两次睡眠仍是"让出"而非真睡


if __name__ == '__main__':
    unittest.main()
