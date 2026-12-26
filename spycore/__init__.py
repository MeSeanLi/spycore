"""spycore —— 一个直连 ``IUIAutomation`` 的轻量 Windows UI Automation 层。

对外只有两组入口：``spycore.uiapp``（元素 / 缓存 / 动作 / 输入）与
``spycore.uiapi``（整树遍历、定位、校验、等待）。本文件只保留历史导出的
COM 边界工具（``ComWorker`` / ``live_worker`` 等），新代码请直接用
``spycore.uiapp`` / ``spycore.uiapi``。
"""

def __getattr__(name):
    """``__version__`` 改成**用到才算**（PEP 562）。

    原先在模块顶层 `from importlib.metadata import version` 再 `version('spycore')`，
    代价实测 **360.9 ms**（`-X importtime`，0.2.18 测：`import spycore.uiapp.quick`
    总 806.7 ms，其中 `importlib.metadata` 占 360.9 ms、`_adapters` 占 107.9 ms）。
    而 `importlib.metadata` 一个包要拉起 `email` / `zipfile` / `csv` 一大串，只为
    读一个版本号字符串。

    用户脚本里真正要看版本号的场合极少（打日志、报 issue），却人人要付这次导入。
    老包 `uiautomation` 没有这笔开销，我们就别自己造一个。

    副作用只有一条：`dir(spycore)` 里不再直接出现 `__version__`，所以下面补了
    ``__dir__``。属性访问、`from spycore import __version__`、`'__version__' in
    spycore.__all__` 全都不变。
    """
    if name == '__version__':
        from importlib.metadata import distributions
        # 优先「真正的安装产物」（*.dist-info）。源码树旁边残留的 `spycore.egg-info`
        # 会以 cwd 的形式混进 sys.path，里面写的是上一次构建的旧版本号——实测
        # 2026-12-26 就出现过：干净 venv 装 0.2.20 轮子，但从 D:\ControlCatcher
        # 这个目录起进程，`__version__` 报 0.2.18（读到了残留 egg-info）。
        # 有 dist-info 就听 dist-info；只有 egg-info（`pip install -e .`）时再退回去。
        val = None
        cands = list(distributions(name='spycore'))
        for dist in cands:
            if str(getattr(dist, '_path', '')).lower().endswith('.dist-info'):
                val = dist.version
                break
        if val is None and cands:
            val = cands[0].version
        if val is None:                         # 源码树直接 import 时没有任何元数据
            val = '0.0.0+source'
        globals()['__version__'] = val          # 只算一次，之后就是普通属性
        return val
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def __dir__():
    return sorted(set(globals()) | {'__version__'})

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

