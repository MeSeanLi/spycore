"""spycore —— 一个直连 ``IUIAutomation`` 的轻量 Windows UI Automation 层。

对外只有两组入口：``spycore.uiapp``（元素 / 缓存 / 动作 / 输入）与
``spycore.uiapi``（整树遍历、定位、校验、等待）。本文件只保留历史导出的
COM 边界工具（``ComWorker`` / ``live_worker`` 等），新代码请直接用
``spycore.uiapp`` / ``spycore.uiapi``。

**0.5.0：顶层名字改成按需取（PEP 562）**。原先这里用两条
``from .com_runtime import ...`` / ``from .live_access import ...`` 把它们全部
拉进来，后果是 ``import spycore.uiapp.quick`` 也会连带导入整个 uiapp/uiapi 栈，
实测 import 段 **221 ms**（`-X importtime`），而老包 ``uiautomation`` 的 import
只有 ~105 ms——**启动慢的那 100 ms 有一半在这里，不在 COM**。

改法：名字→(模块, 属性) 记在 ``_LAZY`` 表里，第一次访问才真导入，之后写回
``globals()``（第二次访问就是普通属性）。公开承诺不变：``__all__`` 原样、
``from spycore import ComWorker`` 照旧可用、``dir(spycore)`` 仍然能看到全部名字。
"""
from importlib import import_module

#: 顶层再导出：名字 → (包内模块, 模块内属性)。顺序与 ``__all__`` 一致。
_LAZY = {
    'COINIT_STA': ('com_runtime', 'COINIT_STA'),
    'ComJob': ('com_runtime', 'ComJob'),
    'ComWorker': ('com_runtime', 'ComWorker'),
    'verify_worker': ('com_runtime', 'verify_worker'),
    'shutdown_verify_worker': ('com_runtime', 'shutdown_verify_worker'),
    'LiveHit': ('live_access', 'LiveHit'),
    'TargetSeed': ('live_access', 'TargetSeed'),
    'RecoverSpec': ('live_access', 'RecoverSpec'),
    'probe_point': ('live_access', 'probe_point'),
    'resolve_seed': ('live_access', 'resolve_seed'),
    'same_granularity': ('live_access', 'same_granularity'),
    'live_worker': ('live_access', 'live_worker'),
    'shutdown_live_worker': ('live_access', 'shutdown_live_worker'),
    'taskbar_seed': ('live_access', 'taskbar_seed'),
}

__all__ = ('__version__', 'COINIT_STA', 'ComJob', 'ComWorker',
           'verify_worker', 'shutdown_verify_worker',
           'LiveHit', 'TargetSeed', 'RecoverSpec',
           'probe_point', 'resolve_seed', 'same_granularity',
           'live_worker', 'shutdown_live_worker', 'taskbar_seed')


def __getattr__(name):
    """``__version__`` 与顶层再导出名字都**用到才算**（PEP 562）。

    ``__version__``：原先在模块顶层 `from importlib.metadata import version` 再
    `version('spycore')`，代价实测 **360.9 ms**（`-X importtime`，0.2.18 测：
    `import spycore.uiapp.quick` 总 806.7 ms，其中 `importlib.metadata` 占
    360.9 ms、`_adapters` 占 107.9 ms）。而 `importlib.metadata` 一个包要拉起
    `email` / `zipfile` / `csv` 一大串，只为读一个版本号字符串。

    副作用只有一条：`dir(spycore)` 里不再直接出现未访问过的东西，所以下面补了
    ``__dir__``。属性访问、`from spycore import __version__`、
    `'__version__' in spycore.__all__` 全都不变。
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
    target = _LAZY.get(name)
    if target is not None:
        module_name, attr = target
        value = getattr(import_module(f'.{module_name}', __name__), attr)
        globals()[name] = value                 # 只算一次，之后就是普通属性
        return value
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def __dir__():
    return sorted(set(globals()) | set(_LAZY) | {'__version__'})
