"""降级自暴露（``spycore.uiapp.diag``）：每条兜底路都得能被数出来。

为什么值得单独一组测试：这个模块的价值不是「有计数器」，而是**计数和真实代码
路径绑得住**。所以这里不只测 API，还扫源码：
- 每个 ``diag.record('x')`` 用的键必须在 ``REASONS`` 里（否则报告里会出现没人认识的键）；
- ``REASONS`` 里每个键必须真的有人在用（否则是「登记了但没埋」，等于假承诺）。
两边一旦对不上，门禁就红——这条是防「加了埋点忘了登记」和「登记了没埋」的。
"""
from __future__ import annotations

import ast
import pathlib
import threading
import unittest

from spycore.uiapp import diag

ROOT = pathlib.Path(__file__).resolve().parents[1]
PKG = ROOT / 'spycore'


def _record_calls() -> dict:
    """扫包里所有 ``diag.record('键')`` 的调用，返回 {键: [文件:行]}。"""
    found: dict[str, list[str]] = {}
    for path in sorted(PKG.rglob('*.py')):
        if '_typelib' in str(path):
            continue
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (isinstance(func, ast.Attribute) and func.attr == 'record'):
                continue
            target = func.value
            if not (isinstance(target, ast.Name) and target.id in ('diag', '_diag')):
                continue
            if len(node.args) != 1 or not isinstance(node.args[0], ast.Constant):
                continue
            if not isinstance(node.args[0].value, str):
                continue
            found.setdefault(node.args[0].value, []).append(
                '%s:%d' % (path.name, node.lineno))
    return found


class RegistryTests(unittest.TestCase):
    def test_every_recorded_key_is_documented(self):
        calls = _record_calls()
        self.assertTrue(calls, '一个埋点都没扫到，扫描逻辑坏了')
        unknown = {k: v for k, v in calls.items() if k not in diag.REASONS}
        self.assertFalse(unknown, '这些键埋了但没登记：%r' % (unknown,))

    def test_every_documented_key_is_used(self):
        calls = _record_calls()
        unused = sorted(set(diag.REASONS) - set(calls))
        self.assertFalse(unused, '这些键登记了但没人用（假承诺）：%r' % (unused,))

    def test_reasons_are_self_explanatory(self):
        for key, text in diag.REASONS.items():
            with self.subTest(reason=key):
                self.assertGreaterEqual(len(text), 8, '说明太短，等于没说：%r' % text)
                self.assertNotIn('TODO', text)

    def test_describe_unknown_key_is_honest(self):
        text = diag.describe('no.such.key')
        self.assertIn('未登记', text)
        self.assertIn('no.such.key', text)


class CounterTests(unittest.TestCase):
    def setUp(self):
        diag.reset()

    def tearDown(self):
        diag.reset()

    def test_record_and_read(self):
        diag.record('action.point_fallback')
        diag.record('action.point_fallback')
        diag.record('locator.probe_fallback')
        counts = diag.counters()
        self.assertEqual(counts['action.point_fallback'], 2)
        self.assertEqual(counts['locator.probe_fallback'], 1)
        self.assertEqual(diag.total(), 3)

    def test_counters_returns_copy(self):
        diag.record('action.point_fallback')
        snapshot = diag.counters()
        snapshot['action.point_fallback'] = 999
        snapshot['乱写的键'] = 1
        self.assertEqual(diag.counters()['action.point_fallback'], 1)
        self.assertNotIn('乱写的键', diag.counters())

    def test_reset_clears(self):
        diag.record('action.point_fallback')
        diag.reset()
        self.assertEqual(diag.counters(), {})
        self.assertEqual(diag.total(), 0)

    def test_unknown_key_still_counted_but_flagged(self):
        """未知键不许抛：计数是观测手段，不能反过来打断自动化。"""
        diag.record('someone.forgot.this')
        self.assertEqual(diag.counters()['someone.forgot.this'], 1)
        self.assertIn('未登记', diag.describe('someone.forgot.this'))

    def test_thread_safe(self):
        n = 4
        rounds = 500

        def work():
            for _ in range(rounds):
                diag.record('action.point_fallback')

        threads = [threading.Thread(target=work) for _ in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(diag.counters()['action.point_fallback'], n * rounds)


class RealPathTests(unittest.TestCase):
    """至少一条**真路径**要能触发：坐标点击回退是可离线造的（不给模式就能退）。"""

    def setUp(self):
        diag.reset()

    def tearDown(self):
        diag.reset()

    def test_point_fallback_is_recorded_by_real_click(self):
        import tkinter as tk
        from spycore.uiapp import actions, quick

        root = tk.Tk()
        root.title('spycore-diag-target')
        root.geometry('240x120+40+40')
        tk.Label(root, text='DIAG').pack()
        btn = tk.Button(root, text='DIAG-BTN')
        btn.pack()
        root.update()
        try:
            win = quick.window('spycore-diag-target')
            self.assertIsNotNone(win, '靶窗没被 UIA 看见，这条测试无从谈起')
            button = None
            for el in win.descendants(cached=False):
                if el.control_type_name == 'Button':
                    button = el
                    break
            self.assertIsNotNone(button, '找不到按钮')
            path = actions.click(button)
            self.assertIn(path, ('Invoke', 'LegacyIAccessible', 'point'))
            if path == 'point':
                self.assertEqual(diag.counters().get('action.point_fallback'), 1)
            else:
                self.assertNotIn('action.point_fallback', diag.counters(),
                                 '走了模式路径却记了坐标回退，口径串了')
        finally:
            root.destroy()


if __name__ == '__main__':
    unittest.main()
