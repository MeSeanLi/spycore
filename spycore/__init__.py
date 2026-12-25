"""GlobalControlSpy 的 COM 边界层。

只放「必须碰 COM / 必须管线程」的代码，且**不依赖主程序**：
``com_runtime`` 管复核任务线程，``live_access`` 把鼠标探测压成纯数据。
界面拿到的永远是数据，不是跨套间的 ``Control``。打包脚本需把本包一起
收进去（见 Make.py 的 hidden_imports 与 Make_nuitka.py 的 include-package）。
"""
from .com_runtime import (COINIT_STA, ComJob, ComWorker,
                          shutdown_verify_worker, verify_worker)
from .live_access import (LiveHit, RecoverSpec, TargetSeed, live_worker,
                          probe_point, resolve_seed, same_granularity,
                          shutdown_live_worker, taskbar_seed)

__all__ = ('COINIT_STA', 'ComJob', 'ComWorker',
           'verify_worker', 'shutdown_verify_worker',
           'LiveHit', 'TargetSeed', 'RecoverSpec',
           'probe_point', 'resolve_seed', 'same_granularity',
           'live_worker', 'shutdown_live_worker', 'taskbar_seed')

