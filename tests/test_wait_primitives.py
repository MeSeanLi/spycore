# -*- coding: utf-8 -*-
"""等待原语：先判一次、按剩余预算睡、等不到抛 UiaTimeout。

单测一律注入假时钟，不真睡 —— 真睡的测试在 CI 上只会贡献抖动。
"""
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


if __name__ == '__main__':
    unittest.main()
