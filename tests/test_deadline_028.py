"""``run_with_deadline``：调用方视角的硬截止。

守的是行为，不是实现：到点必须真的回来，不能像软预算那样被 provider 拖到 6 秒。
同时守两条边界——后台异常要原样带回、超时后后台线程不能拦住进程退出。
"""

from __future__ import annotations

import threading
import time
import unittest

from spycore.uiapp.errors import UiaError, UiaTimeout
from spycore.uiapp.wait import run_with_deadline


class RunWithDeadlineTest(unittest.TestCase):
    def test_returns_value(self):
        self.assertEqual(run_with_deadline(lambda: 42, 1.0), 42)

    def test_hard_cutoff_is_real_wall_clock(self):
        # 软预算的反例：0.15s 预算、调用 sleep 1.5s —— 必须 0.15s 就回来。
        start = time.monotonic()
        with self.assertRaises(UiaTimeout) as info:
            run_with_deadline(lambda: time.sleep(1.5), 0.15, what='慢调用')
        spent = time.monotonic() - start
        self.assertLess(spent, 0.45, f'硬截止失效，实际等了 {spent:.3f}s')
        self.assertTrue(getattr(info.exception, 'hard', False))
        self.assertAlmostEqual(info.exception.budget, 0.15, places=3)
        self.assertIn('慢调用', str(info.exception))

    def test_background_exception_propagates(self):
        class Boom(RuntimeError):
            pass

        def bad():
            raise Boom('炸了')

        with self.assertRaises(Boom):
            run_with_deadline(bad, 1.0)

    def test_uia_error_propagates_unchanged(self):
        def bad():
            raise UiaError('provider 内部失败', op='find_all')

        with self.assertRaises(UiaError) as info:
            run_with_deadline(bad, 1.0)
        self.assertEqual(info.exception.op, 'find_all')

    def test_worker_thread_is_daemon(self):
        seen = {}

        def look():
            seen['daemon'] = threading.current_thread().daemon
            seen['name'] = threading.current_thread().name
            return True

        run_with_deadline(look, 1.0)
        self.assertTrue(seen['daemon'], '后台线程必须是 daemon，否则超时后会拦住进程退出')
        self.assertEqual(seen['name'], 'spycore-deadline')

    def test_zero_budget_still_reports_timeout(self):
        with self.assertRaises(UiaTimeout):
            run_with_deadline(lambda: time.sleep(0.2), 0)


if __name__ == '__main__':
    unittest.main()
