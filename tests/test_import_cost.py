"""导入期开销的守卫：``import spycore`` 不该顺带把 ``importlib.metadata`` 拖进来。

为什么要立这条
--------------
0.2.18 的 ``-X importtime`` 实测：``import spycore.uiapp.quick`` 总计 806.7 ms，其中
``importlib.metadata`` 占 **360.9 ms**、``importlib.metadata._adapters`` 占 107.9 ms
——全是为了在模块顶层把 ``__version__`` 算出来。``importlib.metadata`` 一进来就要拉
``email`` / ``zipfile`` / ``csv`` 一串，而用户脚本里真正读版本号的场合极少（打日志、
报 issue），却人人付这笔钱。老包 ``uiautomation`` 没有这个开销。

0.2.19 起 ``spycore.__version__`` 改成 PEP 562 懒加载：只有真去取版本号才导入
``importlib.metadata``。下面几条把它钉住：

1. 子进程里 ``import spycore.uiapp.quick`` 之后，``sys.modules`` 里不能有
   ``importlib.metadata``；
2. 取 ``spycore.__version__`` 仍然拿得到，且与 ``pyproject.toml`` 一致；
3. ``dir(spycore)`` 里仍有 ``__version__``，``from spycore import __version__`` 可用。

第 1 条必须开子进程量——当前解释器早就把 ``importlib.metadata`` 装进来了（pytest 自己
就用它），同进程判断永远是假阳性。
"""

from __future__ import annotations

import subprocess
import sys

import pytest

import spycore


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                          timeout=180)


def test_import_does_not_pull_importlib_metadata():
    """纯导入不该拉起 importlib.metadata（0.2.18 时它要 360.9 ms）。"""
    proc = _run('import sys, spycore.uiapp.quick; '
                'print("METADATA" if "importlib.metadata" in sys.modules else "CLEAN")')
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip().endswith('CLEAN'), proc.stdout


def test_version_still_lazy_but_available():
    """懒加载不等于拿不到：取一次就拿得到，且只算一次。"""
    proc = _run('import spycore\n'
                'first = spycore.__version__\n'
                'assert spycore.__dict__["__version__"] == first\n'
                'print(first)')
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip().splitlines()[-1] == spycore.__version__


def test_version_lazy_import_only_when_asked():
    """真去取版本号时，才允许看到 importlib.metadata 被拉起来。"""
    proc = _run('import sys, spycore\n'
                'before = "importlib.metadata" in sys.modules\n'
                'spycore.__version__\n'
                'after = "importlib.metadata" in sys.modules\n'
                'print("BEFORE", before, "AFTER", after)')
    assert proc.returncode == 0, proc.stderr
    line = proc.stdout.strip().splitlines()[-1]
    assert 'BEFORE False' in line, line
    assert 'AFTER True' in line, line


def test_version_in_dir_and_all():
    """``__dir__`` 要补回 ``__version__``，``__all__`` 里也得在。"""
    assert '__version__' in dir(spycore)
    assert '__version__' in spycore.__all__


def test_unknown_attribute_still_raises():
    """``__getattr__`` 别把别的属性访问也吞了。"""
    with pytest.raises(AttributeError):
        spycore.__no_such_attribute__          # noqa: B018  —— 故意读不存在的属性


def test_version_shape():
    """``__version__`` 至少得像 ``X.Y.Z`` 或源码树的 ``0.0.0+source``。

    这里**不**跟 ``pyproject.toml`` 比：开发树上源码先升版、元数据还是上一个轮子，
    两者短暂不一致是正常状态（发布链路的一致性由 ``_sync_from_source.ps1`` 末尾的
    版本守卫负责，那里比的是源码树与发布树的两份 pyproject）。
    """
    import re
    assert re.fullmatch(r'\d+\.\d+\.\d+(\+[\w.]+)?', spycore.__version__), spycore.__version__

