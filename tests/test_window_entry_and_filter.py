# -*- coding: utf-8 -*-
"""0.2.24：窗口入口统一（hwnd / as_element）与本地过滤入口 find_one 的单测。"""
import unittest
from unittest import mock

from spycore.uiapp import locator, quick


class FakeElement:
    def __init__(self, name='', aid='', ctype='Button', hwnd=0):
        self._name = name
        self._aid = aid
        self._ctype = ctype
        self._hwnd = hwnd

    @property
    def name(self):
        return self._name

    @property
    def automation_id(self):
        return self._aid

    @property
    def control_type_name(self):
        return self._ctype

    @property
    def class_name(self):
        return 'Fake'

    @property
    def runtime_id(self):
        return '1.2'

    @property
    def native_window_handle(self):
        return self._hwnd

    def __repr__(self):
        return 'FakeElement(%r)' % self._name


class FakeParent:
    """只实现 find_one 会用到的两个入口，用来验证「条件怎么落到搜索上」。"""

    def __init__(self, children):
        self.children = list(children)
        self.calls = []

    def find_all(self, *, cached=True, **exact):
        self.calls.append(('find_all', cached, dict(exact)))
        return [el for el in self.children if _matches(el, exact)]

    def find_first(self, *, scope=None, cached=False, **exact):
        self.calls.append(('find_first', scope, dict(exact)))
        for el in self.children:
            if _matches(el, exact):
                return el
        return None


def _matches(el, exact):
    if 'name' in exact and el.name != exact['name']:
        return False
    if 'automation_id' in exact and el.automation_id != exact['automation_id']:
        return False
    return True


class LevelOfTests(unittest.TestCase):
    def test_control_type_by_name(self):
        level = locator.level_of(control_type='Button')
        self.assertEqual(level.control_type, 50000)

    def test_control_type_by_number(self):
        self.assertEqual(locator.level_of(control_type=50000).control_type, 50000)

    def test_unknown_control_type_rejected(self):
        with self.assertRaises(locator.LocatorError):
            locator.level_of(control_type='NoSuchControl')

    def test_bad_name_type_rejected(self):
        with self.assertRaises(locator.LocatorError):
            locator.level_of(name=5)

    def test_bad_sub_name_rejected(self):
        with self.assertRaises(locator.LocatorError):
            locator.level_of(sub_name=b'x')

    def test_regex_compiled_case_insensitive(self):
        level = locator.level_of(regex_name='^ok$')
        self.assertTrue(level.regex_name.search('OK'))

    def test_bad_regex_rejected(self):
        with self.assertRaises(locator.LocatorError):
            locator.level_of(regex_name='[unclosed')

    def test_regex_wrong_type_rejected(self):
        with self.assertRaises(locator.LocatorError):
            locator.level_of(regex_name=123)

    def test_bad_depth_rejected(self):
        for bad in (-1, 1.5, True, '2'):
            with self.assertRaises(locator.LocatorError):
                locator.level_of(depth=bad)

    def test_bad_index_rejected(self):
        with self.assertRaises(locator.LocatorError):
            locator.level_of(found_index='2')

    def test_needs_filter_flag(self):
        self.assertFalse(locator.level_of(name='a').needs_filter)
        self.assertTrue(locator.level_of(sub_name='a').needs_filter)
        self.assertTrue(locator.level_of(regex_name='a').needs_filter)


class FindOneConditionTests(unittest.TestCase):
    def setUp(self):
        self.items = [FakeElement('确定', 'OK1'), FakeElement('取消', 'C1'),
                      FakeElement('确定并关闭', 'OK2')]
        self.parent = FakeParent(self.items)

    def test_exact_name_uses_single_round_trip(self):
        hit = locator.find_one(self.parent, name='取消')
        self.assertIs(hit, self.items[1])
        self.assertEqual(self.parent.calls[0][0], 'find_first')
        self.assertEqual(self.parent.calls[0][2], {'name': '取消'})

    def test_sub_name_filters_locally(self):
        hit = locator.find_one(self.parent, sub_name='关闭')
        self.assertIs(hit, self.items[2])
        self.assertIn('find_all', [call[0] for call in self.parent.calls])

    def test_regex_name_picks_first(self):
        hit = locator.find_one(self.parent, regex_name='^确定$')
        self.assertIs(hit, self.items[0])

    def test_negative_index_from_tail(self):
        hit = locator.find_one(self.parent, sub_name='确定', found_index=-1)
        self.assertIs(hit, self.items[2])

    def test_index_out_of_range_is_none(self):
        self.assertIsNone(locator.find_one(self.parent, sub_name='确定', found_index=9))

    def test_no_match_is_none(self):
        self.assertIsNone(locator.find_one(self.parent, name='没有这个'))

    def test_level_and_conditions_conflict(self):
        level = locator.level_of(name='取消')
        with self.assertRaises(locator.LocatorError):
            locator.find_one(self.parent, level, name='取消')

    def test_level_kept_working(self):
        level = locator.level_of(name='取消')
        self.assertIs(locator.find_one(self.parent, level), self.items[1])


class WindowDataTests(unittest.TestCase):
    def test_hwnd_added(self):
        data = quick._window_data(FakeElement('WT', hwnd=1234))
        self.assertEqual(data['hwnd'], 1234)
        self.assertEqual(set(data), {'type', 'name', 'aid', 'class_name',
                                     'runtime_id', 'hwnd'})

    def test_hwnd_zero_when_unreadable(self):
        class Boom(FakeElement):
            @property
            def native_window_handle(self):
                raise RuntimeError('boom')

        self.assertEqual(quick._window_data(Boom('WT'))['hwnd'], 0)


class FindTopWindowTests(unittest.TestCase):
    def test_fast_path_returns_dict_with_hwnd(self):
        fake = FakeElement('目标窗', hwnd=99)
        with mock.patch.object(quick, '_from_hwnd_by_title', return_value=fake):
            data = quick.find_top_window('目标窗')
        self.assertEqual(data['name'], '目标窗')
        self.assertEqual(data['hwnd'], 99)

    def test_as_element_returns_element(self):
        fake = FakeElement('目标窗', hwnd=99)
        with mock.patch.object(quick, '_from_hwnd_by_title', return_value=fake):
            self.assertIs(quick.find_top_window('目标窗', as_element=True), fake)

    def test_missing_returns_none(self):
        with mock.patch.object(quick, '_from_hwnd_by_title', return_value=None), \
                mock.patch.object(quick, 'root_element',
                                  side_effect=RuntimeError('no uia')):
            self.assertIsNone(quick.find_top_window('不存在'))
            self.assertIsNone(quick.find_top_window('不存在', as_element=True))


if __name__ == '__main__':
    unittest.main()
