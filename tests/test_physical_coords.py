"""``physical_coords``：坐标入口必须临时钉 per-monitor DPI，退出时还原。

为什么值得单独守：非 100% 缩放下，UNAWARE 线程读 UIA 矩形 / GetCursorPos /
BitBlt 都会拿到虚拟化逻辑坐标，而 SetCursorPos 收物理像素。两边混用会整体
偏 1.25 倍，且只在别人机器上复现。这个开关就是唯一的防线，一旦某个入口漏套
或套了不还原，症状很难查——所以这里既查「钉了」也查「还原了」。
"""

from __future__ import annotations

import unittest
from unittest import mock

from spycore.uiapp import screen


class PhysicalCoordsTest(unittest.TestCase):
    def test_enter_pins_and_exit_restores(self):
        calls = []

        def fake_pin(context=-4):
            calls.append(('pin', context))
            return 'TOKEN'

        def fake_restore(token):
            calls.append(('restore', token))

        with mock.patch.object(screen, '_at_target_context', lambda: False), \
                mock.patch.object(screen, 'pin_thread_dpi_awareness', fake_pin), \
                mock.patch.object(screen, 'restore_thread_dpi_awareness', fake_restore):
            with screen.physical_coords() as guard:
                self.assertIs(guard.__class__, screen.physical_coords)
                self.assertEqual(calls, [('pin', -4)])
        self.assertEqual(calls, [('pin', -4), ('restore', 'TOKEN')])

    def test_restores_on_exception(self):
        restored = []
        with mock.patch.object(screen, '_at_target_context', lambda: False), \
                mock.patch.object(screen, 'pin_thread_dpi_awareness', lambda **k: 'T'), \
                mock.patch.object(screen, 'restore_thread_dpi_awareness',
                                  lambda token: restored.append(token)):
            with self.assertRaises(RuntimeError):
                with screen.physical_coords():
                    raise RuntimeError('boom')
        self.assertEqual(restored, ['T'])

    def test_default_context_is_per_monitor_v2(self):
        self.assertEqual(screen.physical_coords().__enter__.__self__ is not None, True)
        seen = []
        with mock.patch.object(screen, '_at_target_context', lambda: False), \
                mock.patch.object(screen, 'pin_thread_dpi_awareness',
                                  lambda context=-4: seen.append(context) or None), \
                mock.patch.object(screen, 'restore_thread_dpi_awareness', lambda t: None):
            with screen.physical_coords():
                pass
        self.assertEqual(seen, [-4])

    def test_skips_pin_when_thread_already_at_target(self):
        """0.2.31 快路：线程已经是 per-monitor v2 就不再 set/restore 一对调用。"""
        calls = []
        with mock.patch.object(screen, '_at_target_context', lambda: True), \
                mock.patch.object(screen, 'pin_thread_dpi_awareness',
                                  lambda context=-4: calls.append('pin')), \
                mock.patch.object(screen, 'restore_thread_dpi_awareness',
                                  lambda token: calls.append(('restore', token))):
            with screen.physical_coords() as guard:
                self.assertIsNone(guard._token)
        # 快路：不 pin；退出时拿 None 走 restore 的 no-op 分支（真实现里直接 return）
        self.assertEqual(calls, [('restore', None)], '已感知线程不该真的钉一次上下文')

    def test_none_token_restore_is_noop(self):
        # Win7/8 没有 SetThreadDpiAwarenessContext，pin 返回 None；还原必须不炸。
        screen.restore_thread_dpi_awareness(None)


class CoordinateEntriesAreWrappedTest(unittest.TestCase):
    """入口是否真的套了 ``physical_coords`` —— 用行为而非 grep 断言。"""

    def test_element_rect_pins(self):
        """0.2.31 起 rect 是「类型化直读 + 条件钉」：未感知线程必须套 physical_coords。"""
        from types import SimpleNamespace

        from spycore.uiapp import element as element_mod

        seen = []

        class FakeGuard:
            def __enter__(self):
                seen.append('enter')
                return self

            def __exit__(self, *exc):
                seen.append('exit')
                return False

        Element = element_mod.Element
        element = Element.__new__(Element)
        element._cache = None                       # 无子树缓存 -> 热路径
        element._was_readable = False
        element._raw = SimpleNamespace(
            CurrentBoundingRectangle=SimpleNamespace(left=1, top=2, right=3, bottom=4))

        with mock.patch.object(element_mod, 'physical_coords', FakeGuard), \
                mock.patch.object(element_mod, '_at_target_context', lambda: False), \
                mock.patch.object(Element, '_guard_thread', lambda self: None):
            self.assertEqual(element.rect, (1, 2, 3, 4))
        self.assertEqual(seen, ['enter', 'exit'], '未感知线程必须真钉一次')

    def test_cursor_pos_pins(self):
        from spycore.uiapp import input as input_mod

        seen = []

        class FakeGuard:
            def __enter__(self):
                seen.append('enter')
                return self

            def __exit__(self, *exc):
                seen.append('exit')
                return False

        fake_user32 = mock.Mock()
        fake_user32.GetCursorPos.side_effect = lambda ref: (
            setattr(ref._obj, 'x', 7), setattr(ref._obj, 'y', 9), 1)[-1]
        with mock.patch.object(input_mod, 'physical_coords', FakeGuard), \
                mock.patch.object(input_mod, 'user32', fake_user32):
            self.assertEqual(input_mod.cursor_pos(), (7, 9))
        self.assertEqual(seen, ['enter', 'exit'])


if __name__ == '__main__':
    unittest.main()
