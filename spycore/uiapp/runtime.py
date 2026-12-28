"""COM 绑定与共享对象。

只做三件事：把 ``UIAutomationCore`` 类型库绑上来、持有唯一的 ``IUIAutomation``、
提供复用的缓存请求与条件工厂。所有对象都是**线程绑定**的，只在工作线程里用。

类型库说明（0.2.32）：生成物已经随包带在 ``spycore/uiapp/_typelib/``，
绑定顺序是「comtypes.gen 里已有 → 用包内那份 → 最后才现场生成」。现场生成
要在 ``%TEMP%`` 编译三份 ``.py``，冷机实测 64.8~90.5 秒、且 Temp 不可写就崩
（WorkBuddy 独立测试 0.2.31 的 D 项），所以它只是最后的退路。见 :mod:`.typelib`。
"""

from __future__ import annotations

#: 公开面（0.3.1 起显式声明；改/删要走 README 的弃用流程）。
__all__ = [
    'Runtime',
    'thread_runtime',
    'drop_thread_runtime',
]

import threading

from . import diag
from . import typelib
from .props import PROPERTY_IDS, build_tree_cache_request

#: TreeScope 常量（UIAutomationClient 里的枚举值）
SCOPE_ELEMENT = 1
SCOPE_CHILDREN = 2
SCOPE_DESCENDANTS = 4
SCOPE_SUBTREE = 7

#: AutomationElementMode：Full 下 provider 才回结构（拿子级要用）
AutomationElementMode_Full = 1

#: 首次绑定的串行化锁（见 ``Runtime.bind``，外部验收 S-2）。
_BIND_LOCK = threading.Lock()


def _create_uia(uia_mod):
    """创建 ``IUIAutomation``：走 comtypes 核心快路，失败再退回 ``comtypes.client``。

    为什么不用 ``comtypes.client.CreateObject``：``comtypes.client`` 一导入就要拉起
    ``_generate`` / ``_code_cache`` / ``tools.codegenerator``，实测 **48 ms**，而
    ``CreateObject`` 本体只是取 coclass 的 CLSID 再 ``CoCreateInstance``。类型库
    已经在包里（``vendored``/``cached``）时这一大串全是白付，所以直接调
    ``comtypes.CoCreateInstance``（同一 CLSID、同一接口、同一 clsctx=7）。
    任何异常都退回原路径，行为不变。
    """
    import comtypes
    try:
        return comtypes.CoCreateInstance(
            uia_mod.CUIAutomation._reg_clsid_,
            interface=uia_mod.IUIAutomation,
            clsctx=comtypes.CLSCTX_ALL,
        )
    except Exception:
        diag.record('runtime.create_fallback')
        import comtypes.client as cc
        return cc.CreateObject(uia_mod.CUIAutomation, interface=uia_mod.IUIAutomation)


class Runtime:
    """IUIAutomation 的唯一持有者。仅在 COM 工作线程上创建与使用。"""

    def __init__(self) -> None:
        self._uia = None
        self._uia_mod = None
        self._cache_request = None
        self._subtree_request = None
        self._true_condition = None
        self._walker = None
        self._raw_walker = None
        #: 1.1.0：按字段集缓存的请求实例（字段集不变就同用一份）。
        self._request_by_fields: dict = {}

    # ---------------------------------------------------------------- 绑定

    def bind(self) -> None:
        """生成/加载类型库并创建 IUIAutomation。重复调用是空操作。

        首次 ``GetModule`` 会在临时目录现场生成类型库代码，多个线程同时撞进
        来会一起写同一个文件 —— 实测 4 线程冷启动 3/4 失败并抛裸
        ``COMError(-2147467259)``（外部验收 S-2）。这里用模块级锁把**首次**
        绑定串行化；已绑定的对象后续直接返回，不进锁。
        """
        if self._uia is not None:
            return
        with _BIND_LOCK:
            if self._uia is not None:
                return
            # ``comtypes.client`` 只在真要绑定**且**类型库需要现场生成时才导入：它自己
            # 会拉起 codegenerator / _code_cache 一大串，实测 import 段 48 ms。
            # 0.5.0 起：只有 ``generated`` 分支（要 ``cc.GetModule``）才付这笔钱，
            # 正常的 vendored / cached 路径走下面 ``_create_uia`` 的 comtypes 核心快路。
            if typelib.ensure() == 'generated':
                import comtypes.client as cc
                cc.GetModule('UIAutomationCore.dll')
            import comtypes.gen.UIAutomationClient as uia_mod  # 类型库就绪后才能导入

            self._uia_mod = uia_mod
            self._uia = _create_uia(uia_mod)

    @property
    def uia(self):
        if self._uia is None:
            self.bind()
        return self._uia

    @property
    def module(self):
        if self._uia_mod is None:
            self.bind()
        return self._uia_mod

    # ---------------------------------------------------------------- 共享对象

    def root(self):
        """桌面根元素。"""
        return self.uia.GetRootElement()

    @property
    def walker(self):
        """控件视图遍历器：沿父链上溯。每次取都会新建对象，这里缓存一份。"""
        if self._walker is None:
            self._walker = self.uia.ControlViewWalker
        return self._walker

    @property
    def raw_walker(self):
        """**原始视图**遍历器：建树与定位复核都必须用它。

        控件视图会漏掉一层的「壳」元素。实测任务管理器：
        ``RawViewWalker`` 给 ``NativeHWNDHost → TmWindow → Pane(apptab_tables)``，
        控件视图直接给 ``NativeHWNDHost → WdcTab/TmScrollViewer`` —— 少掉的
        那一层正好把按树生成的 ``Depth`` 整体错位，复核必然报「层级没对上」。
        """
        if self._raw_walker is None:
            self._raw_walker = self.uia.RawViewWalker
        return self._raw_walker

    @property
    def true_condition(self):
        """全匹配条件，可反复使用，不要在里面改属性。"""
        if self._true_condition is None:
            self._true_condition = self.uia.CreateTrueCondition()
        return self._true_condition

    @property
    def cache_request(self):
        """16 属性的缓存请求，全进程共用一个实例。

        共用是安全的：``IUIAutomationCacheRequest`` 只描述「要取哪些属性」，
        ``FindAllBuildCache`` 每次调用都按它现取一份新快照。
        """
        if self._cache_request is None:
            req = self.uia.CreateCacheRequest()
            for pid in PROPERTY_IDS.values():
                req.AddProperty(pid)
            self._cache_request = req
        return self._cache_request

    @property
    def subtree_cache_request(self):
        """带 ``TreeScope_Subtree`` 的缓存请求：一次调用把整棵子树装进缓存。

        和 :attr:`cache_request` 的区别只在作用域：那个只缓存被 Find 命中的
        那一个元素，结构（子级指针）不进缓存，于是拿子级必须再问一次
        provider —— 一层一个跨进程往返。这个把整个子树的结构和 16 个属性
        一次带回来，之后 ``GetCachedChildren()`` 纯本地展开。

        ``AutomationElementMode`` 必须是 Full：NoFull 下 provider 不回结构，
        ``GetCachedChildren`` 会一个都取不到。
        """
        if self._subtree_request is None:
            # 请求本体与 gcs 共用一处定义（build_tree_cache_request）：
            # 这里走控制视图 + 建树用的 7 项属性，gcs 补 raw 视图与
            # IsControlElement。两份实现分头维护就会漏掉 Mode=Full 这类前提。
            self._subtree_request = build_tree_cache_request(self.uia)
        return self._subtree_request

    def cache_request_for(self, fields, *, scope=None):
        """按字段集取缓存请求（同字段集共用一个实例）。

        ``fields=None`` 一律退回 1.0.0 的两份固定请求（16 项 / 建树 7 项），
        行为与旧版完全一致；给了字段集就按它构造，并**只**请求这些项。
        字段集是本项目里唯一能线性压掉 provider 成本的口子（见
        :data:`spycore.uiapp.props.IDENTITY_FIELD_KEYS` 的实测备注）。

        ``scope`` 传 :data:`SCOPE_SUBTREE` 得到「一次带整棵子树」的请求；
        不传时与 :attr:`cache_request` 同口径（只缓存命中的那一个元素）。
        """
        if fields is None:
            if scope == SCOPE_SUBTREE:
                return self.subtree_cache_request
            return self.cache_request
        if isinstance(fields, str):
            raise TypeError('fields 要一个属性名可迭代对象，不是单个字符串')
        names = tuple(str(k) for k in fields)
        if not names:
            raise ValueError('fields 不能为空')
        key = (names, None if scope is None else int(scope))
        got = self._request_by_fields.get(key)
        if got is None:
            got = build_tree_cache_request(self.uia, fields=names, scope=key[1])
            self._request_by_fields[key] = got
        return got

    def subtree_cache_request_for(self, fields):
        """同 :meth:`cache_request_for`，固定 ``TreeScope_Subtree``。"""
        return self.cache_request_for(fields, scope=SCOPE_SUBTREE)

    # ---------------------------------------------------------------- 条件工厂

    def property_condition(self, pid: int, value):
        return self.uia.CreatePropertyCondition(pid, value)

    def and_condition(self, *conditions):
        if not conditions:
            return self.true_condition
        result = conditions[0]
        for extra in conditions[1:]:
            result = self.uia.CreateAndCondition(result, extra)
        return result

    def or_condition(self, *conditions):
        if not conditions:
            return self.true_condition
        result = conditions[0]
        for extra in conditions[1:]:
            result = self.uia.CreateOrCondition(result, extra)
        return result

    # ---------------------------------------------------------------- 元素比较

    def compare_elements(self, a, b) -> bool:
        """两个原始元素是不是同一个 UIA 元素（老库 ``ControlsAreSame``）。

        交给 ``CompareElements`` 而不是比 RuntimeId：跨进程回来的两份代理
        量，RuntimeId 相等不等于同一元素（元素可能已被重建），否则会把
        「换了身的同一个位置」误判成命中。

        Python 层传 ``None`` 回 ``False``（那是调用方问「这个是不是那个」，答案确实否）。
        但 COM 抛 ``NULL COM pointer access`` 是另一件事：provider 手上某个指针已经
        空了，说明其中一方**已经失效**，这时回 ``False`` 会让调用方以为「元素换了」，
        实际是「元素没了」，两种处置完全不同。所以按失效抛 ``UiaStale``
        （与 :meth:`Element.same` 的契约一致，外部复核 0.2.15 报告建议-①）。
        """
        if a is None or b is None:
            return False
        from .errors import UiaStale, is_null_pointer     # 局部导入，避免包内循环
        try:
            return bool(self.uia.CompareElements(a, b))
        except Exception as exc:                # noqa: BLE001
            if is_null_pointer(exc):
                raise UiaStale(
                    '有一方指针已空，元素已失效，无法比较',
                    op='compare_elements',
                ) from exc
            raise

    # ---------------------------------------------------------------- 释放

    def release(self) -> None:
        """主动放掉 COM 引用，便于工作线程退出。"""
        self._cache_request = None
        self._true_condition = None
        self._walker = None
        self._uia = None
        self._uia_mod = None

_LOCAL = threading.local()

def thread_runtime() -> Runtime:
    """当前线程的 Runtime：**一个 COM 线程一份**，绝不跨线程传。

    进程里现在有两条常驻 COM 线程（捕获/建树、悬停探测/复核），COM 对象
    有线程亲和性，所以两边各持一份，靠这个函数各取各的。同一线程内重复
    调用拿到的是同一个实例，缓存请求与条件对象不会重复创建。
    """
    runtime = getattr(_LOCAL, 'runtime', None)
    if runtime is None:
        runtime = Runtime()
        _LOCAL.runtime = runtime
    return runtime

def drop_thread_runtime() -> None:
    """线程退出前放掉本线程的 Runtime（CoUninitialize 之前调用）。"""
    runtime = getattr(_LOCAL, 'runtime', None)
    if runtime is not None:
        runtime.release()
        _LOCAL.runtime = None
