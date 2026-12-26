# -*- coding: utf-8 -*-
"""Pattern 常量表与文本读取的行为约定。

钉两件事：

1. **取值**。``PatternId`` 的值抄错不会报错，只会安静地取到另一个模式的接口，
   所以这张表必须逐条对着权威值钉死（基准 = ``uiautomation 2.0.29`` 的
   ``PatternId`` 类，2026-12-25 核）。v0.1.0 就把 ``ScrollItem``/``Window``
   与 ``Transform``/``ScrollItem`` 对调过。
2. **文本读取的优先级**。Text 正文 → Value → Name，且「读到空」与「读不到」
   必须分开：前者返回空串，后者抛 ``UiaError``。
"""
import types
import unittest

from spycore.uiapp.element import Element
from spycore.uiapp.errors import UiaError, UiaPatternUnsupported
from spycore.uiapp.patterns import (ALL_PATTERN_IDS, PATTERN_IDS, interface_name,
                                    pattern_id,
                                    pattern_name)

#: 权威值：抄自 uiautomation 2.0.29 `PatternId`。故意手写而不 import 老包，
#: 这样老包不在环境里时这条断言依然成立。
AUTHORITATIVE = {
    'Invoke': 10000, 'Selection': 10001, 'Value': 10002, 'RangeValue': 10003,
    'Scroll': 10004, 'ExpandCollapse': 10005, 'Grid': 10006, 'GridItem': 10007,
    'MultipleView': 10008, 'Window': 10009, 'SelectionItem': 10010, 'Dock': 10011,
    'Table': 10012, 'TableItem': 10013, 'Text': 10014, 'Toggle': 10015,
    'Transform': 10016, 'ScrollItem': 10017, 'LegacyIAccessible': 10018,
    'ItemContainer': 10019, 'VirtualizedItem': 10020, 'SynchronizedInput': 10021,
    'ObjectModel': 10022, 'Annotation': 10023, 'Text2': 10024, 'Styles': 10025,
    'Spreadsheet': 10026, 'SpreadsheetItem': 10027, 'Transform2': 10028,
    'TextChild': 10029, 'Drag': 10030, 'DropTarget': 10031, 'TextEdit': 10032,
    'CustomNavigation': 10033,
}


class PatternTableValues(unittest.TestCase):
    def test_full_table_matches_authoritative_values(self):
        self.assertEqual(ALL_PATTERN_IDS, AUTHORITATIVE)

    def test_swapped_pairs_are_not_swapped(self):
        # v0.1.0 的具体错法：Window=10016、ScrollItem=10009，正好互换。
        self.assertEqual(PATTERN_IDS['Window'], 10009)
        self.assertEqual(PATTERN_IDS['ScrollItem'], 10017)
        self.assertEqual(ALL_PATTERN_IDS['Transform'], 10016)
        self.assertNotEqual(PATTERN_IDS['Window'], ALL_PATTERN_IDS['Transform'])

    def test_display_table_is_subset_with_same_values(self):
        # 展示表可以短，但绝不能与全量表打架：同名必须同值。
        for name, pid in PATTERN_IDS.items():
            self.assertIn(name, ALL_PATTERN_IDS, name)
            self.assertEqual(pid, ALL_PATTERN_IDS[name], name)

    def test_ids_are_unique(self):
        ids = list(ALL_PATTERN_IDS.values())
        self.assertEqual(len(ids), len(set(ids)))


class PatternNameRoundTrip(unittest.TestCase):
    def test_every_id_resolves(self):
        for name, pid in ALL_PATTERN_IDS.items():
            self.assertEqual(pattern_name(pid), name)

    def test_unknown_id_returns_empty(self):
        self.assertEqual(pattern_name(99999), '')
        self.assertEqual(pattern_name('abc'), '')

    def test_pattern_name_uses_full_table_not_display_table(self):
        # Grid 不在展示表里，但反查必须认得它。
        self.assertNotIn('Grid', PATTERN_IDS)
        self.assertEqual(pattern_name(10006), 'Grid')

    def test_pattern_id_lookup(self):
        self.assertEqual(pattern_id('Grid'), 10006)
        self.assertEqual(pattern_id('没这个'), 0)


class FakePattern:
    def __init__(self, text=None, value=None, raise_on_text=None, raise_on_value=None):
        self._text = text
        self._value = value
        self._raise_on_text = raise_on_text
        self._raise_on_value = raise_on_value
        self.calls = []

    @property
    def DocumentRange(self):
        self.calls.append('DocumentRange')
        outer = self

        class Range:
            def GetText(self, *args):
                outer.calls.append(('GetText', args))
                if outer._raise_on_text is not None:
                    raise outer._raise_on_text
                return outer._text
        return Range()

    @property
    def Value(self):
        self.calls.append('Value')
        if self._raise_on_value is not None:
            raise self._raise_on_value
        return self._value


class FakeElement(Element):
    """只实现文本读取要用到的三个口子，不碰 COM。"""

    def __init__(self, patterns=None, name='', detail='fake'):
        self._patterns = dict(patterns or {})
        self._name = name
        self._detail = detail

    def pattern(self, pattern_id, interface=None):
        return self._patterns.get(pattern_id)

    @property
    def name(self):
        return self._name

    def summary(self):
        return self._detail


TEXT_PID = PATTERN_IDS['Text']
VALUE_PID = PATTERN_IDS['Value']


class TextPriority(unittest.TestCase):
    def test_text_pattern_wins_over_value_and_name(self):
        el = FakeElement({TEXT_PID: FakePattern(text='正文'),
                          VALUE_PID: FakePattern(value='值')}, name='标签')
        self.assertEqual(el.text(), '正文')

    def test_value_wins_over_name(self):
        el = FakeElement({VALUE_PID: FakePattern(value='输入内容')}, name='标签')
        self.assertEqual(el.text(), '输入内容')

    def test_name_is_last_resort(self):
        self.assertEqual(FakeElement(name='只有名字').text(), '只有名字')

    def test_empty_text_falls_back_to_value(self):
        # Text 模式存在但正文是空串：这才是「读到空」，继续往 Value 走。
        el = FakeElement({TEXT_PID: FakePattern(text=''),
                          VALUE_PID: FakePattern(value='值')}, name='标签')
        self.assertEqual(el.text(), '值')

    def test_uses_full_range(self):
        pat = FakePattern(text='全文')
        FakeElement({TEXT_PID: pat}).text()
        self.assertIn(('GetText', (-1,)), pat.calls)

    def test_missing_argument_provider_falls_back_to_no_arg(self):
        class Picky(FakePattern):
            @property
            def DocumentRange(self):
                outer = self

                class Range:
                    def GetText(self, *args):
                        if args:
                            raise TypeError('takes no arguments')
                        return outer._text
                return Range()
        self.assertEqual(FakeElement({TEXT_PID: Picky(text='兜底')}).text(), '兜底')

    def test_read_failure_raises_not_empty(self):
        # 「读不到」不许退化成空值。
        el = FakeElement({VALUE_PID: FakePattern(raise_on_value=RuntimeError('E_FAIL'))})
        with self.assertRaises(UiaError):
            el.text()

    def test_limit_truncates(self):
        el = FakeElement({TEXT_PID: FakePattern(text='0123456789')})
        self.assertEqual(el.text(limit=4), '0123…')
        self.assertEqual(el.text(), '0123456789')


class DocumentText(unittest.TestCase):
    def test_requires_text_pattern(self):
        with self.assertRaises(UiaPatternUnsupported):
            FakeElement({}, detail='<Button>').document_text()

    def test_returns_body(self):
        el = FakeElement({TEXT_PID: FakePattern(text='一整页')})
        self.assertEqual(el.document_text(), '一整页')

    def test_does_not_fall_back_to_name(self):
        # 文档正文语义下，Name 不是正文，不许混进来。
        el = FakeElement({}, name='窗口标题')
        with self.assertRaises(UiaPatternUnsupported):
            el.document_text()


class TypedPattern(unittest.TestCase):
    """``Element.pattern(typed=True)`` 必须 QI 到强类型接口。

    v0.1.0 直接返回 ``GetCurrentPattern`` 给的 ``POINTER(IUnknown)``，
    外部验阅读 ``.Invoke`` / ``.CurrentCanMaximize`` 全抛 AttributeError（B-3）。
    """

    class _RawPat:
        def __init__(self, result=None):
            self.qi = []
            self._result = result

        def QueryInterface(self, itf):
            self.qi.append(itf)
            if self._result is None:
                raise TypeError('不支持此接口')
            return self._result

    class _RawEl:
        def __init__(self, pat=None, boom=None):
            self._pat = pat
            self._boom = boom
            self.got = []

        def GetCurrentPattern(self, pid):
            self.got.append(pid)
            if self._boom is not None:
                raise self._boom
            return self._pat

    def _el(self, raw, module=None):
        el = Element.__new__(Element)
        el._runtime = types.SimpleNamespace(module=module)
        el._raw = raw
        el._cache = None
        el._subtree_cached = False
        return el

    def test_queries_typed_interface(self):
        raw = self._RawPat(result='TYPED')
        el = self._el(self._RawEl(raw), module=types.SimpleNamespace(**{'IUIAutomationInvokePattern': 'ITF'}))
        self.assertEqual(el.pattern(10000), 'TYPED')
        self.assertEqual(raw.qi, ['ITF'])

    def test_falls_back_to_raw_when_no_interface(self):
        raw = self._RawPat(result='TYPED')
        el = self._el(self._RawEl(raw), module=types.SimpleNamespace())
        self.assertEqual(el.pattern(10000), raw)
        self.assertEqual(raw.qi, [])

    def test_falls_back_to_raw_when_qi_refused(self):
        raw = self._RawPat(result=None)   # QI 抛 TypeError
        el = self._el(self._RawEl(raw), module=types.SimpleNamespace(**{'IUIAutomationInvokePattern': 'ITF'}))
        self.assertEqual(el.pattern(10000), raw)

    def test_typed_false_skips_qi(self):
        raw = self._RawPat(result='TYPED')
        el = self._el(self._RawEl(raw), module=types.SimpleNamespace(**{'IUIAutomationInvokePattern': 'ITF'}))
        self.assertEqual(el.pattern(10000, typed=False), raw)
        self.assertEqual(raw.qi, [])

    def test_null_pointer_returns_none(self):
        el = self._el(self._RawEl(boom=ValueError('NULL COM pointer access')))
        self.assertIsNone(el.pattern(10000))

    def test_other_error_is_classified(self):
        el = self._el(self._RawEl(boom=OSError('boom')))
        with self.assertRaises(UiaError):
            el.pattern(10000)

    def test_accepts_name_and_translates_to_id(self):
        # 手写 pattern('Invoke') 是自然写法；以前 str 被直接丢给 comtypes，
        # 报的是 "argument 1: TypeError: 'str' object cannot be interpreted
        # as an integer"（2026-12-27 实测踩到）。
        raw = self._RawPat(result='TYPED')
        el = self._el(self._RawEl(raw), module=types.SimpleNamespace(**{'IUIAutomationInvokePattern': 'ITF'}))
        self.assertEqual(el.pattern('Invoke'), 'TYPED')
        self.assertEqual(el._raw.got, [10000])
        self.assertEqual(raw.qi, ['ITF'])

    def test_name_and_id_share_one_cache_slot(self):
        raw = self._RawPat(result='TYPED')
        el = self._el(self._RawEl(raw), module=types.SimpleNamespace(**{'IUIAutomationInvokePattern': 'ITF'}))
        el.pattern('Invoke')
        el.pattern(10000)
        el.pattern('Invoke')
        self.assertEqual(el._raw.got, [10000])     # 只跨进程问一次

    def test_unknown_name_raises_with_available_names(self):
        el = self._el(self._RawEl())
        with self.assertRaises(UiaError) as ctx:
            el.pattern('Invok')
        msg = str(ctx.exception)
        self.assertIn('Invok', msg)
        self.assertIn('Invoke', msg)               # 列出可用名，便于当场改正
        self.assertEqual(el._raw.got, [])          # 不去撞注定失败的往返


class InterfaceName(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(interface_name(10000), 'IUIAutomationInvokePattern')
        self.assertEqual(interface_name(10009), 'IUIAutomationWindowPattern')
        self.assertEqual(interface_name(10017), 'IUIAutomationScrollItemPattern')

    def test_two_generations(self):
        self.assertEqual(interface_name(ALL_PATTERN_IDS['Text2']), 'IUIAutomationTextPattern2')
        self.assertEqual(interface_name(ALL_PATTERN_IDS['Transform2']), 'IUIAutomationTransformPattern2')

    def test_unknown(self):
        self.assertEqual(interface_name(99999), '')


if __name__ == '__main__':
    unittest.main()
