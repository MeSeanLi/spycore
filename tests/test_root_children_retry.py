"""root_children(cached=True) 在桌面根整体失效时重取一次（离线，不碰 UIA）。

真机冒烟踩到过：窗口正在创建/销毁的那一瞬，``FindAllBuildCache`` 回
``UiaStale``（0x80040201）。处理原则是「清掉进程内缓存的桌面根、重取一次；
仍失败就抛，不静默降级成实时路」。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from spycore.uiapp import quick            # noqa: E402
from spycore.uiapp.errors import UiaStale  # noqa: E402


class _FakeRoot:
    """假桌面根：按预设脚本，第 N 次 children(cached=True) 抛 UiaStale 或返回名单。"""

    def __init__(self, behavior):
        self.behavior = behavior
        self.calls = []

    def children(self, *, cached=False):
        self.calls.append(cached)
        item = self.behavior.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class RootChildrenRetryTest(unittest.TestCase):

    def _run(self, behavior):
        roots = []

        def fake_root_element():
            el = _FakeRoot(behavior)
            roots.append(el)
            return el

        with mock.patch.object(quick, 'root_element', fake_root_element), \
                mock.patch.object(quick, 'thread_runtime', lambda: object()):
            return quick.root_children(cached=True), roots

    def test_retries_once_after_stale(self):
        got, roots = self._run([UiaStale('boom'), ['w1', 'w2']])
        self.assertEqual(got, ['w1', 'w2'])
        # 重取桌面根：两次 root_element，且两次都走缓存路
        self.assertEqual(len(roots), 2)
        self.assertEqual(roots[0].calls, [True])
        self.assertEqual(roots[1].calls, [True])

    def test_second_stale_propagates(self):
        with self.assertRaises(UiaStale):
            self._run([UiaStale('boom'), UiaStale('boom again')])

    def test_plain_path_does_not_retry(self):
        roots = []

        def fake_root_element():
            el = _FakeRoot([UiaStale('boom')])
            roots.append(el)
            return el

        with mock.patch.object(quick, 'root_element', fake_root_element):
            with self.assertRaises(UiaStale):
                quick.root_children()
        self.assertEqual(len(roots), 1)          # 实时路不重试，原样抛

    def test_cached_false_passes_through(self):
        roots = []

        def fake_root_element():
            el = _FakeRoot([['w1']])
            roots.append(el)
            return el

        with mock.patch.object(quick, 'root_element', fake_root_element):
            self.assertEqual(quick.root_children(), ['w1'])
        self.assertEqual(roots[0].calls, [False])


if __name__ == '__main__':
    unittest.main()
