"""按标题拿窗口元素，读矩形和子级。

跑法::

    python examples/03_find_window.py [窗口标题]

不给标题就自动挑一个「有名字的第一个顶层窗口」，所以这个示例在任何一台
正常桌面机上都能直接跑，不需要预先开靶窗。

注意：`quick.window()` 的标题是**完全相等**匹配（和 `quick.find_top_window`
同一口径）。要模糊匹配，先 `quick.top_level()` 自己挑。
"""
import sys

from spycore.uiapp import quick

wanted = sys.argv[1] if len(sys.argv) > 1 else ''
if not wanted:
    for item in quick.top_level():
        if item['name']:
            wanted = item['name']
            break
if not wanted:
    raise SystemExit('没挑到任何有名字的窗口')

print('目标窗口:', wanted)
with quick.com_apartment():
    element = quick.window(wanted)
    if element is None:
        raise SystemExit(f'找不到标题完全等于 {wanted!r} 的窗口')
    print('  矩形:', element.rect)
    print('  automation_id:', element.automation_id)
    print('  子级数:', len(element.children()))
    print('  可点中心:', element.clickable_point())

print('OK')
