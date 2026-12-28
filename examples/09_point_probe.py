"""屏幕点 → 元素：坐标口径的入口。

跑法::

    python examples/09_point_probe.py

`quick.peek_at_point(x, y)` 自带 COM 上下文、返回纯数据，任意线程可调；
它是「按坐标拾取」的推荐入口（老库的 `ControlFromPoint` 对应
`quick.element_from_point`，但那一个要在当前线程的 COM 上下文里用）。

顺便打印一次每块屏的 DPI —— 多屏缩放不一致时，坐标口径靠它来判断。
"""
import sys

from spycore.uiapp import quick, screen

point = (960, 540)
if len(sys.argv) >= 3:
    point = (int(sys.argv[1]), int(sys.argv[2]))

print('每块屏的 DPI:', screen.monitor_dpis())
print('虚拟屏:', screen.virtual_bounds())
print('点', point, '在虚拟屏内:', screen.contains_point(*point))

data = quick.peek_at_point(*point)
print('该点是什么:', data['type'], '|', (data['name'] or '(无名字)')[:40], '| aid =', data['aid'])
if data['type'] in ('', 'Unknown'):
    raise SystemExit('这个点上没有可识别的元素（可能点在桌面空白处）')

print('OK')
