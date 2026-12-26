"""桌面名册缓存路的真机契约：``root_children(cached=True)`` 与默认路口径必须一致。

守两件事：① 缓存路不能少窗口、不能错序（它是「一边列一边算属性」的替代品，
口径错了上游 foundIndex 就全偏）；② 缓存路读 name 不能比默认路慢。

需要能枚举桌面（Windows 真机），CI 排除 ``*_live.py``。
"""

from __future__ import annotations

import time
import unittest

from spycore.uiapp import quick


def _measure(fn, reps: int = 3) -> float:
    fn()
    best = None
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        spent = (time.perf_counter() - t0) * 1000
        best = spent if best is None else min(best, spent)
    return best


class RootChildrenCachedLiveTest(unittest.TestCase):
    def test_same_windows_same_order(self):
        with quick.com_apartment():
            plain = quick.root_children()
            cached = quick.root_children(cached=True)
        self.assertEqual(len(plain), len(cached), '两路窗口数不一致')
        self.assertGreater(len(plain), 0, '桌面上一个窗口都没有？')
        plain_keys = [(el.name, el.automation_id) for el in plain]
        cached_keys = [(el.name, el.automation_id) for el in cached]
        self.assertEqual(plain_keys, cached_keys, '两路口径/顺序不一致')

    def test_cached_reads_not_catastrophically_slower(self):
        with quick.com_apartment():
            def plain():
                return [el.name for el in quick.root_children()[:12]]

            def cached():
                return [el.name for el in quick.root_children(cached=True)[:12]]

            slow = _measure(plain)
            fast = _measure(cached)
        print(f'\n名册 + 12 个 name：默认 {slow:.0f} ms / 缓存 {fast:.0f} ms')
        # 机器上同时有别的负载时，绝对值会漂（同一脚本连跑能差 2~4 倍），
        # 所以这里只守「没有灾难性退化」：缓存路不该比逐项实时慢一倍以上。
        self.assertLess(fast, slow * 2.0, f'缓存路明显更慢（{fast:.0f} vs {slow:.0f} ms）')


class FindFirstCachedLiveTest(unittest.TestCase):
    def test_cached_element_carries_properties(self):
        with quick.com_apartment():
            win = quick.window('spycore-action-target')
            if win is None:
                self.skipTest('没有靶窗（先跑 bench/action_target.ps1）')
            live = win.find_first(automation_id='BTN')
            cached = win.find_first(automation_id='BTN', cached=True)
        self.assertIsNotNone(live, '默认路没找到按钮')
        self.assertIsNotNone(cached, '缓存路没找到按钮')
        self.assertEqual(cached.name, live.name)
        self.assertEqual(cached.rect, live.rect)
        self.assertEqual(cached.control_type, live.control_type)
        self.assertEqual(cached.automation_id, live.automation_id)


if __name__ == '__main__':
    unittest.main()
