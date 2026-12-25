"""COM 工作线程契约：任务串行、异常不吞 done、关闭后可重建。"""
import threading
import unittest

from spycore.com_runtime import (ComWorker, shutdown_verify_worker,
                                 verify_worker)


class ComWorkerContract(unittest.TestCase):
    def setUp(self):
        self.worker = ComWorker()

    def tearDown(self):
        self.worker.close()
        self.worker._thread.join(2)
        self.assertFalse(self.worker._thread.is_alive())
        shutdown_verify_worker()

    def test_result_is_delivered_and_done_is_set(self):
        job = self.worker.submit(lambda a, b: a + b, 2, 3)
        self.assertTrue(job.done.wait(2))
        self.assertTrue(job.is_done())
        self.assertEqual(job.result(), 5)

    def test_exception_is_captured_and_does_not_hang(self):
        def boom():
            raise ValueError('boom')
        job = self.worker.submit(boom)
        self.assertTrue(job.done.wait(2))
        with self.assertRaises(ValueError):
            job.result()

    def test_jobs_are_serial(self):
        order = []
        guard = threading.Event()

        def first():
            guard.wait(2)
            order.append('first')

        def second():
            order.append('second')

        j1 = self.worker.submit(first)
        j2 = self.worker.submit(second)
        guard.set()
        self.assertTrue(j1.done.wait(2))
        self.assertTrue(j2.done.wait(2))
        self.assertEqual(order, ['first', 'second'])

    def test_submit_after_close_is_rejected(self):
        self.worker.close()
        with self.assertRaises(RuntimeError):
            self.worker.submit(lambda: 1)

    def test_verify_worker_is_a_singleton_and_can_restart(self):
        a = verify_worker()
        self.assertIs(a, verify_worker())
        shutdown_verify_worker()
        self.assertIsNot(verify_worker(), a)


if __name__ == '__main__':
    unittest.main()
