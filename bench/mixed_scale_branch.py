"""混合缩放不可真机上改时，验「混合缩放会走的那条路」——在真双屏机器上强制关快路。

背景：Windows 改每显示器缩放要注销才生效，本机不能为了测试把人踢下线。但混合缩放
真正会改变的**只有一件事**：96 DPI 快路关闭，坐标改走「钉 per-monitor v2 再读」。
因此可以在真机上把那条路**强制打开**（monkeypatch `screen._monitors_all_96`），然后
验证它给出的坐标与截图像素、与快路给出的坐标是否一一对齐。

判据（每块屏各一个窗口）：
1. ``rect``（关快路后读）与 ``rect``（快路读）必须逐值相等——两条路给同一个答案，
   否则「换缩放值前后行为一致」这句话不成立；
2. ``grab_window()`` 的宽高必须等于 ``rect`` 的宽高，原点必须等于 ``rect`` 左上角
   ——这是「坐标真的是物理像素」的唯一硬证据；
3. 屏幕点反查（``quick.peek_at_point``）在该窗口中心必须回到同一棵子树里的元素。

跑法：
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe D:\\ControlCatcher\\bench\\mixed_scale_branch.py
"""
from __future__ import annotations

import json
import sys
import tkinter as tk

sys.path.insert(0, r'D:\ControlCatcher')

from spycore.uiapp import capture, quick, screen   # noqa: E402

TITLES = ('spycore-mixed-a', 'spycore-mixed-b')
results = []
failures = []
_SAVED = None


def check(name, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ') + name + (' | ' + str(detail) if detail else ''))
    if not ok:
        failures.append(name)


def force_pinned(on: bool):
    """把「全 96 快路」判据钉成 False（= 混合缩放时的实际分支）。"""
    global _SAVED
    if on:
        if _SAVED is None:
            _SAVED = (screen._monitors_all_96, list(screen._scale_all_96))
        screen._monitors_all_96 = lambda: False          # noqa: SLF001 - 故意的分支注入
        screen._scale_all_96[0] = False
        screen._scale_all_96[1] = float('inf')           # 缓存永不命中（now-stamp 为负）
        screen.refresh_thread_dpi_state()
        screen._scale_all_96[0] = False
        screen._scale_all_96[1] = float('inf')
    elif _SAVED is not None:
        screen._monitors_all_96 = _SAVED[0]              # noqa: SLF001
        screen._scale_all_96[:] = _SAVED[1]
        screen.refresh_thread_dpi_state()
        _SAVED = None


def rect_of(title: str):
    el = quick.window(title)
    if el is None:
        return None, None
    return el, tuple(el.rect)


def shot_agrees(el, rect):
    shot = capture.grab_window(el)
    ok_size = (shot.width, shot.height) == (rect[2] - rect[0], rect[3] - rect[1])
    ok_org = (shot.left, shot.top) == (rect[0], rect[1])
    return ok_size and ok_org, (shot.width, shot.height, shot.left, shot.top)


def main() -> int:
    dpis = screen.monitor_dpis()
    bounds = screen.virtual_bounds()
    print('本机显示器 DPI：', dpis, '虚拟屏：', bounds)

    roots = {}
    for i, title in enumerate(TITLES):
        r = tk.Tk()
        r.title(title)
        x = 80 if i == 0 else 80 + 1920
        r.geometry('320x160+%d+120' % x)
        tk.Label(r, text=title).pack()
        tk.Button(r, text='BTN-%d' % i).pack()
        r.update()
        roots[title] = r

    try:
        for title in TITLES:
            quick.warmup()
            fast_el, fast_rect = rect_of(title)
            check('%s 快路下能取到窗口' % title, fast_el is not None, fast_rect)

            force_pinned(True)
            pinned_el, pinned_rect = rect_of(title)
            check('%s 关快路后能取到窗口' % title, pinned_el is not None, pinned_rect)
            check('%s 快路与关快路 rect 逐值相等' % title, fast_rect == pinned_rect,
                  '%r vs %r' % (fast_rect, pinned_rect))

            ok, detail = shot_agrees(pinned_el, pinned_rect)
            check('%s 抓图像素 == rect（物理像素口径）' % title, ok,
                  'shot=%r rect=%r' % (detail, pinned_rect))

            cx = (pinned_rect[0] + pinned_rect[2]) // 2
            cy = (pinned_rect[1] + pinned_rect[3]) // 2
            root = roots[title]
            root.lift()
            root.attributes('-topmost', True)
            root.update()
            hit = quick.peek_at_point(cx, cy)
            root.attributes('-topmost', False)
            hit_cls = (hit or {}).get('class_name') or ''
            hit_rid = (hit or {}).get('runtime_id') or (0,)
            inside = bool(hit) and hit_cls.startswith('Tk') and bool(hit_rid[0])
            check('%s 屏幕点反查命中本窗口（Tk 子控件）' % title,
                  inside, '%r rid=%r' % (hit_cls, hit_rid))

            results.append({'title': title, 'fast_rect': fast_rect,
                            'pinned_rect': pinned_rect, 'shot': detail,
                            'point_hit': hit_cls, 'point_inside': inside})

            force_pinned(False)
    finally:
        for r in roots.values():
            r.destroy()

    print()
    print(json.dumps({'dpis': dpis, 'virtual': bounds, 'cases': results,
                      'failures': failures}, ensure_ascii=False, indent=1))
    if failures:
        print('失败：', ', '.join(failures))
        return 1
    print('全部通过：关快路的坐标与截图像素、与快路坐标三者对齐')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
