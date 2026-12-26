"""0.2.28 判级语义：三处库内决定的执行证据。

决定的详情写在同一版发布说明里，这里只守行为：

- ``E_ACCESSDENIED`` 不再「二次探测也失败就判失效」，改看历史可达性与进程存活；
- ``find_first(cached=True)`` 用免费缓存复核命中条件，不符按「没找到」；
- 树缓存的属性清单固定 7 项（多塞一项实测更慢），不悄悄扩。
"""

from __future__ import annotations

import threading
import types
import unittest
import warnings
from unittest import mock

from spycore.uiapp.element import Element
from spycore.uiapp.props import PROPERTY_IDS, TREE_PROPERTY_KEYS


class AccessDeniedWidthTest(unittest.TestCase):
    """E_ACCESSDENIED → 失效 or 权限：要按证据分，不能一律判死。"""

    class _Denied(Exception):
        hresult = 0x80070005

    class _Gone(Exception):
        hresult = 0x80040201

    def _element(self, *, pid=None, probe_exc=None, cache=None, readable=False):
        raw = mock.Mock()
        if probe_exc is None:
            raw.GetCurrentPropertyValue.return_value = 4321
        else:
            raw.GetCurrentPropertyValue.side_effect = probe_exc
        element = Element.__new__(Element)
        element._runtime = types.SimpleNamespace(module=None, walker=raw)
        element._raw = raw
        element._cache = cache
        element._subtree_cached = False
        element._was_readable = readable
        element._tid = threading.get_ident()
        return element

    def test_process_gone_is_dead(self):
        cache = {PROPERTY_IDS['process_id']: 999999}
        element = self._element(cache=cache)
        with mock.patch('spycore.uiapp.element._process_alive', return_value=False):
            self.assertTrue(element._looks_dead())

    def test_process_alive_is_permission(self):
        cache = {PROPERTY_IDS['process_id']: 4321}
        element = self._element(cache=cache)
        with mock.patch('spycore.uiapp.element._process_alive', return_value=True):
            self.assertFalse(element._looks_dead())

    def test_gone_style_probe_error_is_dead(self):
        element = self._element(probe_exc=self._Gone('gone'))
        self.assertTrue(element._looks_dead())

    def test_repeated_denial_after_previous_reads_is_dead(self):
        # 「窗口刚关」的典型形态：以前读到过，现在连探针都回 E_ACCESSDENIED。
        element = self._element(probe_exc=self._Denied('denied'), readable=True)
        self.assertTrue(element._looks_dead())

    def test_repeated_denial_without_any_read_is_permission(self):
        # 受保护进程：从头到尾都是 E_ACCESSDENIED，不该被报成「元素没了」。
        element = self._element(probe_exc=self._Denied('denied'), readable=False)
        self.assertFalse(element._looks_dead())

    def test_successful_probe_marks_live(self):
        element = self._element(cache={})
        self.assertFalse(element._looks_dead())


class CachedMatchTest(unittest.TestCase):
    """复核只用缓存，不发跨进程调用；缺项/无缓存一律「判不了」。"""

    def _element(self, cache):
        element = Element.__new__(Element)
        element._cache = cache
        element._subtree_cached = False
        element._was_readable = cache is not None
        element._patterns = None
        element._tid = threading.get_ident()
        return element

    @staticmethod
    def _type_id(_self, value):
        return {'Button': 50000, 'Edit': 50001}.get(value, value)

    def test_matches_reads_only_from_cache(self):
        element = self._element({PROPERTY_IDS['name']: '确定'})
        with mock.patch.object(Element, '_type_id_of', self._type_id):
            self.assertTrue(element._cached_match(name='确定'))
            self.assertFalse(element._cached_match(name='取消'))

    def test_missing_cache_entry_is_unknown(self):
        element = self._element({})
        with mock.patch.object(Element, '_type_id_of', self._type_id):
            self.assertIsNone(element._cached_match(name='确定'))

    def test_no_cache_is_unknown(self):
        element = self._element(None)
        with mock.patch.object(Element, '_type_id_of', self._type_id):
            self.assertIsNone(element._cached_match(name='确定'))

    def test_control_type_compared_as_type_id(self):
        element = self._element({PROPERTY_IDS['control_type']: 50000})
        with mock.patch.object(Element, '_type_id_of', self._type_id):
            self.assertTrue(element._cached_match(control_type='Button'))
            self.assertFalse(element._cached_match(control_type='Edit'))


class FindFirstLocalVerifyTest(unittest.TestCase):
    """provider 给了元素但缓存属性不符：按「没找到」，并提醒一次。"""

    def _parent(self):
        parent = Element.__new__(Element)
        parent._runtime = types.SimpleNamespace(_mismatch_warned=False, module=None,
                                                walker=mock.Mock(), cache_request='CACHE')
        parent._raw = mock.Mock()
        parent._raw.FindFirst.return_value = mock.Mock(name="raw_child")
        parent._cache = None
        parent._subtree_cached = False
        parent._was_readable = True
        parent._patterns = None
        parent._tid = threading.get_ident()
        return parent

    def test_mismatch_returns_none_with_one_warning(self):
        parent = self._parent()
        with mock.patch.object(Element, '_condition', lambda self, **kw: 'COND'), \
                mock.patch.object(Element, '_alive_ok', create=True), \
                mock.patch('spycore.uiapp.element._alive', return_value=mock.Mock()):
            fake = mock.Mock()
            fake._cached_match.return_value = False
            with mock.patch('spycore.uiapp.element.Element', return_value=fake):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter('always')
                    got = parent.find_first(name='确定', cached=True)
        self.assertIsNone(got)
        messages = [str(w.message) for w in caught]
        self.assertEqual(len([m for m in messages if '不符' in m]), 1)

    def test_match_returns_element(self):
        parent = self._parent()
        with mock.patch.object(Element, '_condition', lambda self, **kw: 'COND'), \
                mock.patch('spycore.uiapp.element._alive', return_value=mock.Mock()):
            fake = mock.Mock()
            fake._cached_match.return_value = True
            with mock.patch('spycore.uiapp.element.Element', return_value=fake):
                got = parent.find_first(name='确定', cached=True)
        self.assertIs(got, fake)


class TreeKeysStableTest(unittest.TestCase):
    def test_tree_cache_keeps_seven_keys(self):
        # 多塞属性实测更慢（4829 节点：7 项 1079ms，多一项 +1295ms），锁住。
        self.assertEqual(len(TREE_PROPERTY_KEYS), 7)
        self.assertEqual(TREE_PROPERTY_KEYS,
                         ('runtime_id', 'rect', 'control_type',
                          'name', 'automation_id', 'class_name', 'is_offscreen'))


if __name__ == '__main__':
    unittest.main()
