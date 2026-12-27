# -*- coding: utf-8 -*-
"""UIA 类型库：优先用随包带的生成物，不再依赖运行期现场编译。

``comtypes`` 的正常流程是 ``cc.GetModule('UIAutomationCore.dll')``：读注册表里的
类型库、用 ``midl`` 风格的包装生成三份 ``.py``、写进 ``%TEMP%\\comtypes_cache``。
这条路的两个代价都实测过（WorkBuddy 独立测试 0.2.31 的 D 项）：

* **冷生成 64.8~90.5 秒**（同一台机器热了以后 180 ms）；
* 目标机 ``%TEMP%`` 不可写就彻底失败，而这是运维工作站上很常见的配置。

这里的做法：把生成物打进包里（``spycore/uiapp/_typelib/``），首次用到类型库时
先试 ``comtypes.gen`` 里已有的（用户以前跑过 comtypes 就有），没有就把包内这份
注册进 ``sys.modules``，最后才退回 ``GetModule`` 现场生成。

**为什么注册 sys.modules 而不是复制文件到 Temp**：复制仍要写 Temp，等于没解决
第二个问题；而 comtypes 自己也是靠 ``sys.modules['comtypes.gen.X']`` 认模块的，
注册进来的模块对 ``import comtypes.gen.UIAutomationClient`` 完全等价。

**版本兼容**：生成物是 comtypes 1.5.x 的格式（``_check_version`` 只对 4.3+ 的
老版本报错）。万一用户装的 comtypes 与生成物不兼容，``install_vendored`` 会
把注册进去的半成品清掉、返回 False，由调用方退回 ``GetModule``。

**版本闸只按 major.minor 放行**：comtypes 生成的每个模块里都有一行
``_check_version('1.5.0', <时间戳>)``，装的 comtypes 只要不是这个**精确**版本就直接
``ImportError: Wrong version``（干净 venv 实测过：包内 1.5.0 的生成物在 comtypes 1.5.1
下一行都跑不了，静默退回现场生成）。所以加载时把那行换成我们自己的检查：
major.minor 相同就放行（生成物只用到 ``COMMETHOD`` / ``GUID`` / ``IUnknown`` 这些
跨补丁版本不变的东西），major.minor 不同就报错、由调用方退回 ``GetModule``。

**怎么升级这份生成物**：在任意一台 Windows 上删掉
``%TEMP%\\comtypes_cache\\Python3xx-*\\comtypes\\gen\\UIAutomationClient*`` 与
``_944...py``、``_00020430...py``，``cc.GetModule('UIAutomationCore.dll')`` 重新
生成，把这三个文件原样抄进 ``_typelib/``，然后跑 ``tests/test_typelib_vendor.py``。
"""
from __future__ import annotations

#: 内部模块：类型库三件套的落地与校验，不对外承诺。
#: 显式空元组 = 内部模块，不算公开面，也不承诺任何名字。
__all__ = ()

import importlib.util
import re
import sys
import threading
from pathlib import Path

#: (对外模块名, 包内文件名)，**顺序即加载顺序**：stdole → UIAutomationClient 主库 → 门面。
MODULES = (
    ('comtypes.gen._00020430_0000_0000_C000_000000000046_0_2_0',
     '_00020430_0000_0000_C000_000000000046_0_2_0.py'),
    ('comtypes.gen._944DE083_8FB8_45CF_BCB7_C477ACB2F897_0_1_0',
     '_944DE083_8FB8_45CF_BCB7_C477ACB2F897_0_1_0.py'),
    ('comtypes.gen.UIAutomationClient', 'UIAutomationClient.py'),
)

#: 门面模块名：调用方 ``import comtypes.gen.UIAutomationClient`` 拿到的就是它。
FACADE = MODULES[-1][0]

_DIR = Path(__file__).with_name('_typelib')
_LOCK = threading.Lock()

def vendored_files() -> list[Path]:
    """包内三个生成物的绝对路径（按加载顺序）；用来做「确实带进轮子了」的断言。"""
    return [_DIR / name for _name, name in MODULES]

#: 生成物里那一行版本检查；换成我们按 major.minor 判的闸。
_VERSION_CALL = re.compile(r"_check_version\(\s*[\'\"]([0-9.]+)[\'\"]\s*,[^)]*\)")

def _comtypes_major_minor() -> str:
    raw = getattr(sys.modules.get('comtypes'), '__version__', '') or ''
    parts = raw.split('.')
    return '.'.join(parts[:2]) if len(parts) >= 2 else raw

def _patch_source(name: str, text: str) -> str:
    """把生成物里的精确版本检查换成 major.minor 检查。"""
    def repl(match):
        declared = match.group(1)
        return (f"_spycore_check_version({declared!r})")

    patched = _VERSION_CALL.sub(repl, text)
    if patched == text:
        return text                        # 没有那行（更新版本的生成器可能改了写法）
    return patched

def _check_version_compat(declared: str) -> None:
    installed = _comtypes_major_minor()
    want = '.'.join(declared.split('.')[:2])
    if installed and want and installed != want:
        raise ImportError(
            f'包内类型库是 comtypes {declared} 生成的，当前装的是 {installed}；'
            'major.minor 不同就不再兼容，改走 GetModule 现场生成')

def _load_compat(module_name: str, path: Path, *, register: bool = True):
    """按源码加载包内生成物，加载前把精确版本检查换成 major.minor 检查。

    只改这一行：其余源码逐字执行（`sys.modules` 里注册的模块对象与正常 import
    出来的等价，comtypes 自己也是这么认模块的）。
    """
    text = path.read_text(encoding='utf-8')
    patched = _patch_source(module_name, text)
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader(module_name, loader=None))
    module.__file__ = str(path)
    module._spycore_check_version = _check_version_compat   # noqa: SLF001 - 生成物要调
    if register:
        sys.modules[module_name] = module
    code = compile(patched, str(path), 'exec')
    exec(code, module.__dict__)                                # noqa: S102 - 执行我们自己的生成物
    return module

def install_vendored() -> bool:
    """把包内生成物注册进 ``sys.modules``；成功 True，任何一步失败都回滚成 False。

    失败不抛：调用方还有 ``GetModule`` 这条退路，装包环境有点怪的时候不该在
    导入链上炸掉（这条链在 arm 上是 ``import spycore``）。
    """
    with _LOCK:
        # 生成物之间是**属性引用**（`comtypes.gen._944...IUnknown`），只塞
        # sys.modules 不够：还得把子模块挂成 `comtypes.gen` 的属性，否则
        # 第二个文件执行到 `class X(comtypes.gen._00020430...IUnknown)` 就
        # AttributeError（第一版就是这么失败的）。
        import comtypes.gen as gen_pkg

        added = []
        try:
            for module_name, file_name in MODULES:
                short = module_name.rsplit('.', 1)[-1]
                if module_name not in sys.modules:
                    path = _DIR / file_name
                    spec = importlib.util.spec_from_file_location(module_name, path)
                    if spec is None or spec.loader is None:
                        raise ImportError(f'加载不了包内类型库：{path}')
                    # 先登记再执行：生成物里有互相 import，必须先能被找到。
                    module = _load_compat(module_name, path, register=True)
                    added.append(module_name)
                else:
                    module = sys.modules[module_name]
                setattr(gen_pkg, short, module)
        except BaseException:                # noqa: BLE001 - 任何失败都退回 GetModule
            for module_name in added:
                sys.modules.pop(module_name, None)
                short = module_name.rsplit('.', 1)[-1]
                if getattr(gen_pkg, short, None) is not None:
                    try:
                        delattr(gen_pkg, short)
                    except AttributeError:
                        pass
            return False
        return True

def ensure() -> str:
    """保证类型库可用，返回这次走的是哪条路：``cached`` / ``vendored`` / ``generated``。

    * ``cached``：``comtypes.gen`` 里已经有（用户以前跑过 comtypes），零成本。
    * ``vendored``：用了随包带的那份，**不碰 Temp**。
    * ``generated``：两条都不行，交给调用方 ``GetModule`` 现场生成（65~90 秒的
      那条老路，也是唯一会写 Temp 的路）。
    """
    # 千万别用 `import comtypes.gen.UIAutomationClient` 去探「在不在」：
    # comtypes.gen 装了 meta path finder，**导入就会触发现场生成**，正是本节要
    # 避免的 64~90 秒（干净 venv 里实测过：预热超时 180 秒，卡的就是这一下）。
    # 所以只看 sys.modules，没有就直接上包内那份。
    if FACADE in sys.modules:
        return 'cached'
    return 'vendored' if install_vendored() else 'generated'

def loaded_from_package() -> bool:
    """当前 ``comtypes.gen.UIAutomationClient`` 是不是来自包内那份（供测试与归因用）。"""
    module = sys.modules.get(FACADE)
    if module is None:
        return False
    module_file = getattr(module, '__file__', None)
    return bool(module_file) and Path(module_file).parent == _DIR
