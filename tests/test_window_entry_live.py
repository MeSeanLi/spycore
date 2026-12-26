# -*- coding: utf-8 -*-
"""0.2.24 真机验收：窗口入口统一 + 本地过滤入口（需要动作靶窗，否则 skip）。"""
import unittest

from spycore.uiapp import locator, quick

REQUESTED = 'spycore-action-target'


def target():
    try:
        return quick.window(REQUESTED)
    except Exception:
        return None


class WindowEntryLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.win = target()
        if cls.win is None:
            raise unittest.SkipTest(f'靶窗 {REQUESTED} 不在（bench/action_target.ps1）')

    def test_find_top_window_dict_has_hwnd(self):
        data = quick.find_top_window(REQUESTED)
        self.assertIsNotNone(data)
        self.assertEqual(data['name'], REQUESTED)
        self.assertGreater(data['hwnd'], 0)
        self.assertEqual(data['hwnd'], self.win.native_window_handle)
        self.assertEqual(set(data), {'type', 'name', 'aid', 'class_name',
                                     'runtime_id', 'hwnd'})

    def test_as_element_matches_quick_window(self):
        el = quick.find_top_window(REQUESTED, as_element=True)
        self.assertIsNotNone(el)
        self.assertTrue(el.same(self.win))

    def test_missing_window_is_none(self):
        self.assertIsNone(quick.find_top_window('绝对不存在的窗口标题-0.2.24'))


class FindOneLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.win = target()
        if cls.win is None:
            raise unittest.SkipTest(f'靶窗 {REQUESTED} 不在')

    def test_exact_name_single_round_trip(self):
        btn = locator.find_one(self.win, name='BTN')
        self.assertIsNotNone(btn)
        self.assertEqual(btn.name, 'BTN')
        self.assertEqual(btn.control_type_name, 'Button')

    def test_sub_name_local_filter(self):
        hit = locator.find_one(self.win, sub_name='TN')
        self.assertIsNotNone(hit)
        self.assertIn('TN', hit.name)
        self.assertEqual(hit.name, 'BTN')

    def test_regex_name_matches(self):
        hit = locator.find_one(self.win, regex_name='^CHK$')
        self.assertIsNotNone(hit)
        self.assertEqual(hit.control_type_name, 'CheckBox')

    def test_depth_one_tail_index(self):
        hit = locator.find_one(self.win, sub_name='', depth=1, found_index=-1)
        self.assertIsNotNone(hit)
        kids = self.win.children()
        self.assertTrue(hit.same(kids[-1]))

    def test_miss_is_none(self):
        self.assertIsNone(locator.find_one(self.win, name='没有这个控件'))

    def test_unknown_control_type_raises(self):
        with self.assertRaises(locator.LocatorError):
            locator.find_one(self.win, control_type='NoSuchControlType')


if __name__ == '__main__':
    unittest.main()
