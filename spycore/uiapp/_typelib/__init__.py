# -*- coding: utf-8 -*-
"""随包带的 UIA 类型库生成物（comtypes 现场生成的结果，只在类型库升级时手工重生成）。

为什么带这一份：``comtypes.client.GetModule('UIAutomationCore.dll')`` 首次调用
会在 ``%TEMP%\\comtypes_cache`` **现场编译**类型库并写文件。两个后果都实测过：

* 冷机第一次要 65~90 秒（WorkBuddy 独立测试 0.2.31 的 D 项；我们自己的干净
  venv 也量到 76 秒的首次事件注册）；
* 目标机 ``%TEMP%`` 不可写（锁定的运维工作站、某些沙箱）就直接失败。

所以把生成物 vendor 进包，运行期优先用这份；加载失败再退回 ``GetModule``。
文件内容是 comtypes 生成的，不要手改 —— 升级方式是删掉重新生成（见
``spycore/uiapp/typelib.py`` 顶部说明）。

三个文件的依赖顺序：``_00020430...``（stdole）→ ``_944...``（UIAutomationClient 主
类型库）→ ``UIAutomationClient``（对外的门面，名字就是它对外的模块名）。
"""
