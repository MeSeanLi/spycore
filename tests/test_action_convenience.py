# -*- coding: utf-8 -*-
"""成品动作（select / toggle / expand / collapse / set_value / get_value / close_window）。

约定只有两条，各自成对测：

1. 有该模式 → 调到正确的成员；没有 → ``ActionUnsupported``（能力边界，不是崩溃）。
2. provider 在成员内部报错 → 翻成 ``UiaError`` 家族往上抛，**不许**变成「悄悄没做」。
"""
import unittest

from spycore.uiapp import actions as A
from spycore.uiapp.errors import UiaError
from spycore.uiapp.patterns import PATTERN_IDS


class Recorder:
    """记录被调到的成员名与参数；行为可以注入异常。"""

    def __init__(self, **members):
        self.calls = []
        for name, behaviour in members.items():
            setattr(self, name, self._wrap(name, behaviour))

    def _wrap(self, name, behaviour):
        def call(*args):
            self.calls.append((name, args))
            if isinstance(behaviour, BaseException):
                raise behaviour
            return behaviour
        return call


class ValueRecorder:
    """属性型成员（``Value`` / ``CurrentValue`` 等）不走调用，直接取值。"""

    def __init__(self, value=None, boom=None):
        self._value = value
        self._boom = boom

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        if self._boom is not None:
            raise self._boom
        return self._value


class El:
    def __init__(self, patterns=None):
        self._patterns = dict(patterns or {})

    def pattern(self, pid, interface=None):
        return self._patterns.get(pid)


class SelectTests(unittest.TestCase):
    def test_select_calls_select(self):
        pat = Recorder(Select=None)
        A.select(El({PATTERN_IDS['SelectionItem']: pat}))
        self.assertEqual(pat.calls, [('Select', ())])

    def test_missing_pattern_is_unsupported(self):
        with self.assertRaises(A.ActionUnsupported):
            A.select(El())

    def test_is_selected_reads_property(self):
        pat = ValueRecorder(value=True)
        self.assertTrue(A.is_selected(El({PATTERN_IDS['SelectionItem']: pat})))


class ToggleTests(unittest.TestCase):
    def test_toggle_calls_toggle(self):
        pat = Recorder(Toggle=None)
        A.toggle(El({PATTERN_IDS['Toggle']: pat}))
        self.assertEqual(pat.calls, [('Toggle', ())])

    def test_toggle_state_reads_property(self):
        pat = ValueRecorder(value=1)
        self.assertEqual(A.toggle_state(El({PATTERN_IDS['Toggle']: pat})), 1)

    def test_missing_pattern_is_unsupported(self):
        with self.assertRaises(A.ActionUnsupported):
            A.toggle(El())


class ExpandCollapseTests(unittest.TestCase):
    def test_expand_and_collapse_hit_right_members(self):
        pat = Recorder(Expand=None, Collapse=None)
        el = El({PATTERN_IDS['ExpandCollapse']: pat})
        A.expand(el)
        A.collapse(el)
        self.assertEqual(pat.calls, [('Expand', ()), ('Collapse', ())])

    def test_expand_state(self):
        pat = ValueRecorder(value=1)
        self.assertEqual(A.expand_state(El({PATTERN_IDS['ExpandCollapse']: pat})), 1)


class ValueTests(unittest.TestCase):
    def test_set_value_passes_string(self):
        pat = Recorder(SetValue=None)
        A.set_value(El({PATTERN_IDS['Value']: pat}), 42)
        self.assertEqual(pat.calls, [('SetValue', ('42',))])

    def test_get_value_reads_current_value(self):
        pat = ValueRecorder(value='abc')
        self.assertEqual(A.get_value(El({PATTERN_IDS['Value']: pat})), 'abc')

    def test_get_value_none_becomes_empty_string(self):
        pat = ValueRecorder(value=None)
        self.assertEqual(A.get_value(El({PATTERN_IDS['Value']: pat})), '')

    def test_readonly_failure_raises_uia_error(self):
        # provider 拒绝写入：必须是 UiaError，不能静默返回。
        pat = Recorder(SetValue=RuntimeError('E_FAIL'))
        with self.assertRaises(UiaError):
            A.set_value(El({PATTERN_IDS['Value']: pat}), 'x')


class WindowCloseTests(unittest.TestCase):
    def test_close_calls_window_pattern(self):
        pat = Recorder(Close=None)
        A.close_window(El({PATTERN_IDS['Window']: pat}))
        self.assertEqual(pat.calls, [('Close', ())])

    def test_non_window_is_unsupported(self):
        with self.assertRaises(A.ActionUnsupported):
            A.close_window(El())


if __name__ == '__main__':
    unittest.main()
