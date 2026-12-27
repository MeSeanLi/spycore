"""COM 工作线程。

UIA 的每个调用都是跨进程的，在 Tk 主线程上直接调会把界面拖死；而且
COM 对象有线程亲和性，在哪个线程创建就必须在哪个线程用。所以线程模型只有一条：

    所有 IUIAutomation 对象都活在这条线程上，外界只拿 Future 和纯数据。

套间固定 STA（``COINIT_APARTMENTTHREADED``）。这是 UIA 的惯例，也是
第三方探针（pywinauto / uiautomation）默认的口味——以后哪怕同时开着老工具，
也不会因为套间不一致而互相卡死。
"""

from __future__ import annotations

#: 内部模块：常驻 UIA 工作线程，对外入口是 spycore.uiapi 与 spycore.uiapp.quick。
#: 显式空元组 = 内部模块，不算公开面，也不承诺任何名字。
__all__ = ()

import queue
import threading
from concurrent.futures import Future

import comtypes

from .runtime import Runtime, drop_thread_runtime, thread_runtime
from .screen import pin_thread_dpi_awareness, restore_thread_dpi_awareness

class UiaWorker:
    """一条常驻 COM 线程 + 任务队列。"""

    def __init__(self, name: str = 'uia-worker') -> None:
        self._queue: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._loop, name=name, daemon=True)
        self._thread.start()

    # ---------------------------------------------------------------- 线程体

    def _loop(self) -> None:
        # 线程级 DPI 感知必须先钉：不感知的线程在 125% 屏上拿到的是虚拟化坐标，
        # UIA 矩形会整体缩成 4/5（实测差 1.25 倍）。见 screen.pin_thread_dpi_awareness。
        dpi_token = pin_thread_dpi_awareness()
        comtypes.CoInitialize()                       # STA
        try:
            while True:
                item = self._queue.get()
                if item is None:                      # 关闭信号
                    return
                fn, args, kwargs, future = item
                if not future.set_running_or_notify_cancel():
                    continue
                try:
                    future.set_result(fn(*args, **kwargs))
                except BaseException as exc:          # noqa: BLE001 - 全部转交给 Future
                    future.set_exception(exc)
        finally:
            drop_thread_runtime()
            comtypes.CoUninitialize()
            restore_thread_dpi_awareness(dpi_token)

    # ---------------------------------------------------------------- 提交

    @property
    def runtime(self) -> Runtime:
        """仅在工作线程内可用（线程亲和性由这里兜住，别的线程拿不到）。"""
        if threading.current_thread() is not self._thread:
            raise RuntimeError('Runtime 只能在工作线程内使用')
        return thread_runtime()

    def submit(self, fn, *args, **kwargs) -> Future:
        """把 ``fn`` 排到工作线程执行，立刻返回 Future。"""
        future: Future = Future()
        self._queue.put((fn, args, kwargs, future))
        return future

    def call(self, fn, *args, timeout: float = 30.0, **kwargs):
        """同步执行并等结果。只能在非工作线程里调，禁止在工作线程内部自调用。"""
        return self.submit(fn, *args, **kwargs).result(timeout)

    # ---------------------------------------------------------------- 关闭

    def close(self, timeout: float = 2.0) -> bool:
        """投关闭信号并等线程退出。返回是否干净退出。"""
        self._queue.put(None)
        self._thread.join(timeout)
        return not self._thread.is_alive()

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()
