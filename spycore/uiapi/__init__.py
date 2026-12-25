"""工程侧 UIA API（建 Node 树、会话、进程守卫）—— **不属于产品访问层**。

产品（``gcs/``）一次都没有 import 过这里：GUI 建树走 ``gcs.lazy_tree.LazyTree``，
重认走 ``gcs.model``，定位走 ``spycore.uiapp.locator``。这里是给
``_team/`` 下的复现脚本、benchmark 与测试用的：要「一次性把整棵树建成纯数据」
时才用它，比如缓存/活体建树对比、资源监视器整树压测。

放在 ``spycore.uiapi`` 而不是 ``spycore.uiapp``，就是为了让这条边界写在目录上：
产品访问层只有 ``uiapp``，谁 import 了 ``uiapi`` 就说明那是工程工具，不是产品。
"""

from __future__ import annotations

from .session import UiaSession
from .walk import Node, build_tree

__all__ = ['Node', 'UiaSession', 'build_tree']
