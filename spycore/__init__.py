"""spycore —— 一个直连 ``IUIAutomation`` 的轻量 Windows UI Automation 层。

对外只有两组入口：``spycore.uiapp``（元素 / 缓存 / 动作 / 输入）与
``spycore.uiapi``（整树遍历、定位、校验、等待）。本文件只保留历史导出的
COM 边界工具（``ComWorker`` / ``live_worker`` 等），新代码请直接用
``spycore.uiapp`` / ``spycore.uiapi``。
"""
from importlib.metadata import PackageNotFoundError, version as _dist_version

try:                                            # 装好的包读元数据
    __version__ = _dist_version('spycore')
except PackageNotFoundError:                    # 源码树直接 import 时没有元数据
    __version__ = '0.0.0+source'

from .com_runtime import (COINIT_STA, ComJob, ComWorker,
                          shutdown_verify_worker, verify_worker)
from .live_access import (LiveHit, RecoverSpec, TargetSeed, live_worker,
                          probe_point, resolve_seed, same_granularity,
                          shutdown_live_worker, taskbar_seed)

__all__ = ('__version__', 'COINIT_STA', 'ComJob', 'ComWorker',
           'verify_worker', 'shutdown_verify_worker',
           'LiveHit', 'TargetSeed', 'RecoverSpec',
           'probe_point', 'resolve_seed', 'same_granularity',
           'live_worker', 'shutdown_live_worker', 'taskbar_seed')

