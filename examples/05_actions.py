"""动作层：能用 Pattern 就用 Pattern，不行才退坐标点击。

跑法（先起靶窗）::

    powershell -ExecutionPolicy Bypass -File bench\\action_target.ps1
    python examples/05_actions.py

靶窗不在就打印 SKIP 退出 0 —— 示例不该因为环境缺东西算失败。
"""
from spycore.uiapp import actions, quick

TARGET = 'spycore-action-target'

with quick.com_apartment():
    window = quick.window(TARGET)
    if window is None:
        print(f'SKIP 没找到 {TARGET}，先跑 bench/action_target.ps1')
        raise SystemExit(0)

    button = window.find_first(automation_id='BTN')
    print('按钮:', button.name, '| 可点中心:', button.clickable_point())
    print('点一下走的路:', actions.click(button))

    check = window.find_first(automation_id='CHK')
    print('复选框切换后状态:', actions.toggle(check), '（0 关 / 1 开 / 2 混合）')

    edit = window.find_first(automation_id='EDT')
    if edit is not None:
        before = actions.get_value(edit)
        actions.set_value(edit, before + 'x')
        print('写值:', repr(before), '->', repr(actions.get_value(edit)))

print('OK')
