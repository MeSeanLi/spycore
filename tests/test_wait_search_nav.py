# -*- coding: utf-8 -*-
"""0.2.22 三组补充：带超时轮询的查找、兄弟/末子导航、11 个额外属性。

纯假对象，不碰 COM、不真睡（假时钟推进）。
要钉住的语义：
1. ``wait.find_first`` 命中即返回**元素**，条件原样转发，``depth``/``scope`` 不传就不带；
2. 等不到抛 ``UiaTimeout``，消息里带条件与轮询次数（不是干巴巴一句超时）；
3. ``wait.window`` 轮询的是 ``quick.window`` 的返回值，超时消息带标题；
4. 导航三兄弟都走 raw 视图 walker、NULL 指针一律当「没有」；
5. 额外属性读不到（NULL 指针）返回各自的安全空值，不抛。
"""
import unittest
from unittest import mock

from spycore.uiapp import wait as W
from spycore.uiapp import element as E
from spycore.uiapp.element import Element
from spycore.uiapp.errors import UiaTimeout
from spycore.uiapp.props import EXTRA_PROPERTY_IDS

SELF = object()


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class NullPointer(ValueError):
    """模拟 comtypes 的 ``ValueError('NULL COM pointer access')``。"""


class FakeConditionRuntime:
    true_condition = 'TRUE'

    def __init__(self):
        self.raw_walker = FakeWalker({})
        self.calls = []

    def property_condition(self, pid, value):
        return ('prop', pid, value)

    def and_condition(self, *conds):
        return ('and', conds)


class FakeWalker:
    def __init__(self, table):
        self.table = table
        self.calls = []

    def _one(self, method, raw):
        self.calls.append((method, raw))
        return self.table.get((method, raw))

    def GetFirstChildElement(self, raw):
        return self._one('GetFirstChildElement', raw)

    def GetLastChildElement(self, raw):
        return self._one('GetLastChildElement', raw)

    def GetNextSiblingElement(self, raw):
        return self._one('GetNextSiblingElement', raw)

    def GetPreviousSiblingElement(self, raw):
        return self._one('GetPreviousSiblingElement', raw)

    def GetParentElement(self, raw):
        return self._one('GetParentElement', raw)


class Recorder:
    """假 parent：按给定序列返回 find_first 结果，并记下收到的条件。"""

    def __init__(self, results):
        self.results = list(results)
        self.kwargs = []
        self.raw = 'fake-raw'          # wait 本身不读 raw，只要求存在

    def find_first(self, **kwargs):
        self.kwargs.append(kwargs)
        return self.results.pop(0) if self.results else None


class FindFirstWaitTests(unittest.TestCase):
    def test_returns_element_as_soon_as_found(self):
        clk = FakeClock()
        good = object()
        parent = Recorder([None, None, good])
        got = W.find_first(parent, 5.0, 0.1, name='就绪',
                           clock=clk.clock, sleep=clk.sleep)
        self.assertIs(got, good)
        self.assertEqual(len(parent.kwargs), 3)
        self.assertAlmostEqual(clk.now, 0.2)        # 前两次各睡 0.1

    def test_conditions_forwarded_verbatim(self):
        clk = FakeClock()
        parent = Recorder([object()])
        W.find_first(parent, 1.0, 0.05, name='a', automation_id='EDT', control_type=50004,
                     clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(parent.kwargs[0],
                         {'name': 'a', 'automation_id': 'EDT', 'control_type': 50004})

    def test_depth_and_scope_not_forwarded_when_not_given(self):
        clk = FakeClock()
        parent = Recorder([object()])
        W.find_first(parent, 1.0, 0.05, name='a', clock=clk.clock, sleep=clk.sleep)
        self.assertNotIn('depth', parent.kwargs[0])
        self.assertNotIn('scope', parent.kwargs[0])

    def test_depth_and_scope_forwarded_when_given(self):
        clk = FakeClock()
        parent = Recorder([object()])
        W.find_first(parent, 1.0, 0.05, depth=1, scope=2,
                     clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(parent.kwargs[0], {'depth': 1, 'scope': 2})

    def test_timeout_message_carries_conditions_and_polls(self):
        clk = FakeClock()
        parent = Recorder([])
        with self.assertRaises(UiaTimeout) as ctx:
            W.find_first(parent, 1.0, 0.25, name='永不到', clock=clk.clock, sleep=clk.sleep)
        msg = str(ctx.exception)
        self.assertIn("name='永不到'", msg)
        self.assertIn('轮询', msg)
        self.assertEqual(ctx.exception.polls, 5)     # t=0,0.25,0.5,0.75,1.0 → 第 5 次超时
        self.assertAlmostEqual(ctx.exception.elapsed, 1.0)

    def test_zero_timeout_polls_exactly_once(self):
        clk = FakeClock()
        parent = Recorder([])
        with self.assertRaises(UiaTimeout):
            W.find_first(parent, 0, 0.05, name='x', clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(len(parent.kwargs), 1)


class WaitWindowTests(unittest.TestCase):
    def test_polls_quick_window_and_returns_element(self):
        clk = FakeClock()
        sentinel = object()
        with mock.patch('spycore.uiapp.quick.window', side_effect=[None, sentinel]) as win:
            got = W.window('另存为', 2.0, 0.1, clock=clk.clock, sleep=clk.sleep)
        self.assertIs(got, sentinel)
        self.assertEqual(win.call_count, 2)
        win.assert_called_with('另存为')

    def test_timeout_message_carries_title(self):
        clk = FakeClock()
        with mock.patch('spycore.uiapp.quick.window', return_value=None):
            with self.assertRaises(UiaTimeout) as ctx:
                W.window('不存在', 0.5, 0.1, clock=clk.clock, sleep=clk.sleep)
        self.assertIn('不存在', str(ctx.exception))


class DescribeTests(unittest.TestCase):
    def test_empty_conditions(self):
        self.assertEqual(W._describe({}), '')

    def test_unknown_keys_collapse_to_count(self):
        self.assertEqual(W._describe({'weird': 1, 'other': 2}), '（2 项条件）')


def make_element(table=None, raw='raw'):
    """``table`` 形如 ``{('GetLastChildElement', 'raw'): 'child-raw'}``。"""
    rt = FakeConditionRuntime()
    rt.raw_walker.table = dict(table or {})
    return Element(rt, raw), rt


class NavigationTests(unittest.TestCase):
    def test_last_child_uses_raw_walker(self):
        el, rt = make_element({('GetLastChildElement', 'raw'): 'c-last'})
        got = el.last_child()
        self.assertEqual(got.raw, 'c-last')
        self.assertEqual(rt.raw_walker.calls, [('GetLastChildElement', 'raw')])

    def test_next_and_previous_sibling(self):
        el, rt = make_element({('GetNextSiblingElement', 'raw'): 's2',
                               ('GetPreviousSiblingElement', 'raw'): 's0'})
        self.assertEqual(el.next_sibling().raw, 's2')
        self.assertEqual(el.previous_sibling().raw, 's0')

    def test_null_pointer_means_none_not_error(self):
        el, rt = make_element({})

        def boom(_raw):
            raise NullPointer('NULL COM pointer access')
        rt.raw_walker.GetLastChildElement = boom
        rt.raw_walker.GetNextSiblingElement = boom
        rt.raw_walker.GetPreviousSiblingElement = boom
        self.assertIsNone(el.last_child())
        self.assertIsNone(el.next_sibling())
        self.assertIsNone(el.previous_sibling())

    def test_navigation_never_enumerates_children(self):
        el, rt = make_element({('GetNextSiblingElement', 'raw'): 's2'})
        el.next_sibling()
        self.assertEqual(len(rt.raw_walker.calls), 1)   # 只走一步


class ExtraPropertyTests(unittest.TestCase):
    """11 个额外属性：取值口径 + 读不到时的安全空值。"""

    def _read(self, attr, value):
        el, _ = make_element()
        with mock.patch.object(E, 'live_value', return_value=value):
            return getattr(el, attr)

    def test_bool_properties(self):
        for attr in ('is_password', 'is_content_element', 'is_required_for_form'):
            self.assertTrue(self._read(attr, True))
            self.assertFalse(self._read(attr, False))

    def test_is_data_valid_for_form_defaults_true_when_unreadable(self):
        el, _ = make_element()
        with mock.patch.object(E, 'live_value', side_effect=NullPointer('NULL COM pointer access: 该属性无值')):
            self.assertTrue(el.is_data_valid_for_form)      # 读不到不冤判

    def test_text_properties(self):
        self.assertEqual(self._read('item_status', '正在下载'), '正在下载')
        self.assertEqual(self._read('item_type', '文件夹'), '文件夹')
        self.assertEqual(self._read('aria_role', 'button'), 'button')
        self.assertEqual(self._read('aria_properties', 'checked:true'), 'checked:true')
        self.assertEqual(self._read('provider_description', 'Microsoft: MSAA Proxy'),
                         'Microsoft: MSAA Proxy')

    def test_int_properties(self):
        self.assertEqual(self._read('orientation', 1), 1)
        self.assertEqual(self._read('culture', 2052), 2052)

    def test_none_value_uses_empty_default(self):
        self.assertEqual(self._read('item_status', None), '')
        self.assertEqual(self._read('orientation', None), 0)
        self.assertFalse(self._read('is_password', None))

    def test_pids_match_uia_table(self):
        # 这几个 id 写错会静默读到别的属性，钉死。
        self.assertEqual(EXTRA_PROPERTY_IDS['IsPassword'], 30019)
        self.assertEqual(EXTRA_PROPERTY_IDS['ItemStatus'], 30026)
        self.assertEqual(EXTRA_PROPERTY_IDS['ItemType'], 30021)
        self.assertEqual(EXTRA_PROPERTY_IDS['ProviderDescription'], 30107)
        self.assertEqual(len(EXTRA_PROPERTY_IDS), 11)


if __name__ == '__main__':
    unittest.main()
