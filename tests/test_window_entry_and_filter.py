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

    # --- 0.2.25：快路已知句柄就不再读 NativeWindowHandle ---
    def test_known_hwnd_skips_property_read(self):
        class Boom(FakeElement):
            @property
            def native_window_handle(self):
                raise AssertionError('快路已知句柄时不该再读 NativeWindowHandle')

        data = quick._window_data(Boom('WT'), 3477720)
        self.assertEqual(data['hwnd'], 3477720)
        self.assertEqual(set(data), {'type', 'name', 'aid', 'class_name',
                                     'runtime_id', 'hwnd'})

    def test_known_hwnd_wins_over_element_value(self):
        """hwnd 参数是 Win32 给的，比元素自己的属性更可信（元素可能是代理窗）。"""
        data = quick._window_data(FakeElement('WT', hwnd=1), 777)
        self.assertEqual(data['hwnd'], 777)


class FindTopWindowTests(unittest.TestCase):
    def test_fast_path_returns_dict_with_win32_hwnd(self):
        fake = FakeElement('目标窗')
        with mock.patch.object(quick, '_hwnd_by_title', return_value=99), \
                mock.patch.object(quick, '_element_by_title', return_value=fake):
            data = quick.find_top_window('目标窗')
        self.assertEqual(data['name'], '目标窗')
        # fake 自己的 native_window_handle 是 0；拿到 99 就证明句柄来自 Win32 快路
        self.assertEqual(data['hwnd'], 99)

    def test_as_element_returns_element(self):
        fake = FakeElement('目标窗', hwnd=99)
        with mock.patch.object(quick, '_hwnd_by_title', return_value=99), \
                mock.patch.object(quick, '_element_by_title', return_value=fake):
            self.assertIs(quick.find_top_window('目标窗', as_element=True), fake)

    def test_name_mismatch_falls_back_to_slow_path(self):
        """句柄拿到但名字不符 → 不吃快路，退回去搜（不能把像的当命中）。"""
        with mock.patch.object(quick, '_hwnd_by_title', return_value=99), \
                mock.patch.object(quick, '_element_by_title', return_value=None), \
                mock.patch.object(quick, 'root_element',
                                  side_effect=RuntimeError('no uia')):
            self.assertIsNone(quick.find_top_window('目标窗'))

    def test_missing_returns_none(self):
        with mock.patch.object(quick, '_hwnd_by_title', return_value=0), \
                mock.patch.object(quick, 'root_element',
                                  side_effect=RuntimeError('no uia')):
            self.assertIsNone(quick.find_top_window('不存在'))
            self.assertIsNone(quick.find_top_window('不存在', as_element=True))


class TypeIdZeroTests(unittest.TestCase):
    """WB 第六轮建议-①：判零必须落在 ``_as_type_id`` 这个公共咽喉上。

    0.2.24 只在 ``level_of`` 里判，``parse([('Control', {'ControlType': '拼错'})])``
    照样静默给出 ``Level(type=0)``——条件被悄悄丢掉，搜出来一堆无关元素。
    """

    def test_as_type_id_rejects_unknown(self):
        with self.assertRaises(locator.LocatorError):
            locator._as_type_id('NoSuchType')

    def test_parse_rejects_unknown_control_type_param(self):
        with self.assertRaises(locator.LocatorError):
            locator.parse([('Control', {'ControlType': 'NoSuchType'})])

    def test_parse_keeps_valid_types(self):
        self.assertEqual(locator.parse([('Button', {})])[0].control_type, 50000)
        self.assertEqual(
            locator.parse([('Control', {'ControlType': 'Button'})])[0].control_type, 50000)

    def test_known_names_still_resolve(self):
        self.assertEqual(locator._as_type_id('Button'), 50000)
        self.assertEqual(locator._as_type_id(50000), 50000)
        self.assertEqual(locator._as_type_id('50000'), 50000)


class ElementConditionTypeTests(unittest.TestCase):
    """``control_type`` 传字符串/拼错名字时要翻译成 UiaError，不能炸裸 COMError。"""

    def test_int_passthrough(self):
        from spycore.uiapp.element import Element
        self.assertEqual(Element._type_id_of(50000), 50000)

    def test_name_resolved(self):
        from spycore.uiapp.element import Element
        self.assertEqual(Element._type_id_of('Button'), 50000)

    def test_numeric_string_resolved(self):
        from spycore.uiapp.element import Element
        self.assertEqual(Element._type_id_of('50000'), 50000)

    def test_unknown_name_raises_uia_error(self):
        from spycore.uiapp.element import Element
        from spycore.uiapp.errors import UiaError
        with self.assertRaises(UiaError):
            Element._type_id_of('NoSuchType')

    def test_bool_rejected(self):
        from spycore.uiapp.element import Element
        from spycore.uiapp.errors import UiaError
        with self.assertRaises(UiaError):
            Element._type_id_of(True)


if __name__ == '__main__':
    unittest.main()
