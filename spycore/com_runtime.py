"""COM 线程运行时：全进程唯一的复核工作线程。

这是「碰 COM / 不碰 COM」的分层边界。本模块自己初始化 COM 并持有那条
长驻线程，**不反过来依赖主程序**；主文件只把任务函数交给它，拿回纯数据。
这样拆包时调整导入顺序也不会改变套间模型和线程归属。

套间由 :mod:`comtypes` 初始化（STA），不再借道 ``uiautomation`` 的线程
初始化上下文管理器——那条链连的是同一个 ``UIAutomationCore``，但多一层包。

单文件入口 ``GlobalControlSpyV120.py`` 从这里重导出，界面代码无需认识包。
"""
from __future__ import annotations

#: 公开面（0.3.1 起显式声明；改/删要走 README 的弃用流程）。
__all__ = [
    'ComJob',
    'ComWorker',
    'verify_worker',
    'shutdown_verify_worker',
]

import queue
import threading

import comtypes

#: 本进程唯一的 COM 套间模型：STA(2)。实测（.venv Python 3.14）：comtypes
#: 首次 import 按 ``sys.coinit_flags`` 定套间，没设就是 STA；pywinauto 首次
#: import 会主动探测 MTA(0)，失败才退回 STA，并把结果**写回**这个全局。
#: 谁先被 import 决定整个进程是 STA 还是 MTA —— comtypes 先 → 2，
#: pywinauto 先 → 0，且后者没有任何警告。主程序在按需导入 pywinauto 时
#: 会把这次改写关在函数内（见 pywinauto_toolkit 的 finally），单测锁住它。
COINIT_STA = 2

class ComJob:
    """提交给 COM 线程的一次任务；Tk 只轮询 ``done``，绝不阻塞等结果。"""
    __slots__ = ('fn', 'args', 'done', 'value', 'error')

    def __init__(self, fn, args):
        self.fn, self.args = fn, args
        self.done = threading.Event()
        self.value = None
        self.error = None

    def is_done(self):
        return self.done.is_set()

    def result(self):
        if self.error is not None:
            raise self.error
        return self.value

class ComWorker:
    """一条长驻线程、一次 CoInitialize：所有复核 COM 调用都在这里串行。

    单线程顺带解决了 pywinauto ``Timings`` 全局的问题：
    ``evaluate_pywinauto_locator`` 会临时改全局超时再还原，两次并发复核
    就会互相改对方的默认值。任务天然排队，不必再加锁。

    另一条实测约束：pywinauto 的 COM 客户端是模块级缓存，属于第一次
    初始化它的那个套间。主线程先跑过一次，工作线程再跑同一条链会卡住
    （15s 无返回）；只在工作线程初始化则每步 0.04s。所以**必须**让
    pywinauto 的首次调用发生在且只发生在这条线程上。
    """

    def __init__(self):
        self._q = queue.Queue()
        self._closed = False
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name='SpyVerify')
        self._thread.start()

    def _run(self):
        comtypes.CoInitialize()          # STA，见模块顶部说明
        try:
            while True:
                job = self._q.get()
                if job is None:
                    return
                try:
                    job.value = job.fn(*job.args)
                except BaseException as exc:      # 异常也不许吞掉 done 标记
                    job.error = exc
                finally:
                    job.done.set()
        finally:
            comtypes.CoUninitialize()

    def submit(self, fn, *args):
        # 与 close 共用一把锁：否则 close 的 None 哨兵可能先入队、submit
        # 的任务落在哨兵之后，线程已经退出，job.done 永远不会置位。
        with self._lock:
            if self._closed:
                raise RuntimeError('COM 工作线程已关闭')
            job = ComJob(fn, args)
            self._q.put(job)
            return job

    def close(self, timeout=2.0):
        """请求退出并等待线程结束；返回是否已确认退出。

        哨兵排在已有任务之后，不丢已提交的活。``timeout`` 是有界等待：
        目标程序的 COM 调用可能一时不返回，退出路径不能无限挂住；超时后
        线程仍是 daemon，进程退出会收掉它，但不能再假装已经完成
        CoUninitialize。
        """
        with self._lock:
            if self._closed:
                return not self._thread.is_alive()
            self._closed = True
            self._q.put(None)
            thread = self._thread
        if thread is threading.current_thread():
            return False
        thread.join(timeout)
        return not thread.is_alive()

_VERIFY_WORKER = None
_VERIFY_LOCK = threading.Lock()

def verify_worker():
    """全进程共用这一条复核线程（惰性创建，退出时 shutdown）。"""
    global _VERIFY_WORKER
    with _VERIFY_LOCK:
        if _VERIFY_WORKER is None:
            _VERIFY_WORKER = ComWorker()
        return _VERIFY_WORKER

def shutdown_verify_worker():
    """关掉进程内那个共享的「复核」工作线程（幂等，没起过就直接返回）。

    正常收尾不必调；只有想在自己控制的地方（比如测试 tearDown、退出钩子）
    显式收摊时才用。关掉后下次调用会重新懒启动一条。
    """
    global _VERIFY_WORKER
    with _VERIFY_LOCK:
        worker = _VERIFY_WORKER
    if worker is None:
        return
    worker.close()
    with _VERIFY_LOCK:
        if _VERIFY_WORKER is worker:
            _VERIFY_WORKER = None
