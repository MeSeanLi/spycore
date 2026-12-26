# -*- coding: utf-8 -*-
"""输入层单测：只测能纯算的部分（按键解析、坐标归一化、矩形取点）。

真的 SendInput 不在这里发：单测不该动用户的鼠标。发送路径的验证靠活体探针
（``_team`` 里的 ``_probe_*``），这里钉住的是「解析对不对」和「多屏坐标算得对不对」。
"""
import unittest
from unittest import mock

from spycore.uiapp import input as I


class KeyParsing(unittest.TestCase):
    def test_plain_text_is_one_token(self):
        self.assertEqual(I.parse_keys('abc'), [('text', 'abc')])

    def test_named_key_is_split_out(self):
        self.assertEqual(I.parse_keys('a{TAB}b'),
                         [('text', 'a'), ('key', 'TAB'), ('text', 'b')])

    def test_case_insensitive_names(self):
        self.assertEqual(I.parse_keys('{enter}'), [('key', 'ENTER')])

    def test_literal_brace(self):
        self.assertEqual(I.parse_keys('{{'), [('text', '{')])

    def test_unknown_name_raises(self):
        with self.assertRaises(ValueError):
            I.parse_keys('{WIBBLE}')

    def test_unclosed_brace_raises(self):
        with self.assertRaises(ValueError):
            I.parse_keys('a{ENTER')

    def test_empty_is_empty(self):
        self.assertEqual(I.parse_keys(''), [])


class CoordinateNormalization(unittest.TestCase):
    def test_primary_screen_center_is_about_half(self):
        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 1920, 1080)):
            # 宽高各 1920/1080：除数用 宽-1 后，正中是 960*65535/1919 与 540*65535/1079
            self.assertEqual(I.normalize(960, 540), (32785, 32798))

    def test_round_trip_is_pixel_exact(self):
        """归一化必须可逆：送出去的坐标还原回像素还是同一个点。

        以前除数用「宽高本身」，3840 宽屏上点 168 实际落在 167（差一个像素），
        点 1 px 宽的目标就丢了。这里对整条边抽样做往返校验。
        """
        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 3840, 1080)):
            for x in (0, 1, 2, 168, 1919, 1920, 3838, 3839):
                nx, _ = I.normalize(x, 0)
                back = round(nx * 3839 / 65535)
                self.assertEqual(back, x, f'x={x} 往返成 {back}')

    def test_negative_origin_screen_is_offset(self):
        """副屏在主屏左边（原点 -1920）时，点 (0,0) 必须落在虚拟屏里，不能跑到主屏。"""
        with mock.patch.object(I, 'virtual_screen', return_value=(-1920, 0, 3840, 1080)):
            nx, ny = I.normalize(-1920, 0)
            self.assertEqual(nx, 0)
            self.assertEqual(ny, 0)
            # 主屏左上角 (0,0) 应该在虚拟屏的正中
            nx, ny = I.normalize(0, 0)
            self.assertAlmostEqual(nx, 32768, delta=30)

    def test_points_outside_virtual_screen_are_clamped(self):
        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 1920, 1080)):
            self.assertEqual(I.normalize(-500, -500), (0, 0))
            self.assertEqual(I.normalize(99999, 99999), (65535, 65535))


class ClickPoint(unittest.TestCase):
    def test_center_of_rect(self):
        with mock.patch.object(I, 'click') as clicked:
            point = I.click_center((100, 200, 140, 240))
        self.assertEqual(point, (120, 220))
        clicked.assert_called_once_with(120, 220, button='left', count=1)

    def test_degenerate_rect_is_still_clickable(self):
        with mock.patch.object(I, 'click') as clicked:
            point = I.click_center((10, 20, 10, 20))
        self.assertEqual(point, (10, 20))
        clicked.assert_called_once()


class HumanLikeSwitch(unittest.TestCase):
    """拟人轨迹开关：默认关、可全局开、可单次覆盖、可当上下文用。"""

    def setUp(self):
        self.old = I.human_like_profile()
        I.set_human_like(False, steps=16, duration=0.10)

    def tearDown(self):
        I.set_human_like(self.old['enabled'], steps=self.old['steps'],
                         duration=self.old['duration'])

    def test_default_is_off_and_fast_path_is_one_move_plus_one_click(self):
        self.assertFalse(I.human_like_profile()['enabled'])
        with mock.patch.object(I.user32, 'SetCursorPos', return_value=1) as setpos, \
                mock.patch.object(I, '_send') as sent:
            I.click(100, 200)
        # 快速路径：1 次直接定位（SetCursorPos）+ 1 批按键事件（不是逐步移动）
        self.assertEqual(setpos.call_count, 1)
        self.assertEqual(sent.call_count, 1)

    def test_set_returns_previous_profile(self):
        I.set_human_like(True, steps=8, duration=0.2)
        old = I.set_human_like(False)          # 只关开关，不动步数与时长
        self.assertEqual(old, {'enabled': True, 'steps': 8, 'duration': 0.2})
        self.assertEqual(I.human_like_profile(),
                         {'enabled': False, 'steps': 8, 'duration': 0.2})

    def test_context_manager_restores_even_on_error(self):
        with self.assertRaises(RuntimeError):
            with I.human_like(True, steps=4, duration=0.05):
                self.assertTrue(I.human_like_profile()['enabled'])
                raise RuntimeError('炸')
        self.assertFalse(I.human_like_profile()['enabled'])
        self.assertEqual(I.human_like_profile()['steps'], 16)

    def test_human_move_interpolates_and_lands_exactly(self):
        I.set_human_like(True, steps=5, duration=0.05)
        points = []

        def fake_move(x, y):
            points.append((x, y))

        with mock.patch.object(I, 'cursor_pos', return_value=(0, 0)), \
                mock.patch.object(I, 'move_to', side_effect=fake_move), \
                mock.patch.object(I.time, 'sleep') as slept:
            I._move_human(100, 200)
        self.assertEqual(len(points), 5)
        self.assertEqual(points[-1], (100, 200))            # 最后一步必须精确到位
        # smoothstep(0.2) = 0.104 → 第一步只走到 10% 左右（缓入）
        self.assertEqual(points[0], (10, 21))
        self.assertLess(points[0][0], points[1][0])
        self.assertEqual(slept.call_count, 4)               # 最后一步之后不再睡
        for call in slept.call_args_list:
            self.assertAlmostEqual(call.args[0], 0.01, places=6)

    def test_human_click_moves_in_steps_then_clicks(self):
        I.set_human_like(True, steps=4, duration=0.04)
        with mock.patch.object(I, 'cursor_pos', return_value=(0, 0)), \
                mock.patch.object(I.user32, 'SetCursorPos', return_value=1) as setpos, \
                mock.patch.object(I, '_send') as sent, \
                mock.patch.object(I.time, 'sleep'):
            I.click(40, 80)
        # 4 步轨迹（每步一次 SetCursorPos，末步 factor=1 精确落点）+ 1 批按下抬起
        # 0.2.14 前这里是无条件多一次 move_to（第三方复核建议-3）；
        # 0.2.26 起轨迹步进改走 SetCursorPos，不再产生输入事件
        self.assertEqual(setpos.call_count, 4)
        self.assertEqual(setpos.call_args_list[-1].args, (40, 80))
        self.assertEqual(sent.call_count, 1)

    def test_single_call_override(self):
        I.set_human_like(False, steps=4, duration=0.04)
        with mock.patch.object(I, 'cursor_pos', return_value=(0, 0)), \
                mock.patch.object(I.user32, 'SetCursorPos', return_value=1) as setpos, \
                mock.patch.object(I, '_send') as sent, \
                mock.patch.object(I.time, 'sleep'):
            I.click(40, 80, human=True)        # 全局关，单次开
        self.assertEqual(setpos.call_count, 4)
        self.assertEqual(sent.call_count, 1)
        self.assertFalse(I.human_like_profile()['enabled'])
        self.assertFalse(I.human_like_profile()['enabled'])

    def test_click_center_forwards_human(self):
        with mock.patch.object(I, 'click') as clicked:
            I.click_center((100, 200, 140, 240), human=True)
        clicked.assert_called_once_with(120, 220, button='left', count=1, human=True)

    def test_click_center_omits_human_when_not_given(self):
        with mock.patch.object(I, 'click') as clicked:
            I.click_center((100, 200, 140, 240))
        clicked.assert_called_once_with(120, 220, button='left', count=1)

    def test_unknown_cursor_falls_back_to_direct_move(self):
        I.set_human_like(True, steps=8, duration=0.08)
        with mock.patch.object(I, 'cursor_pos', return_value=None), \
                mock.patch.object(I, 'move_to') as moved:
            I._move_human(10, 20)
        moved.assert_called_once_with(10, 20)

    def test_cursor_already_at_target_does_nothing(self):
        I.set_human_like(True, steps=8, duration=0.08)
        with mock.patch.object(I, 'cursor_pos', return_value=(10, 20)), \
                mock.patch.object(I, 'move_to') as moved:
            I._move_human(10, 20)
        moved.assert_not_called()

    def test_ease_is_monotone_between_0_and_1(self):
        values = [I._ease(i / 10) for i in range(11)]
        self.assertEqual(values[0], 0.0)
        self.assertEqual(values[-1], 1.0)
        self.assertEqual(values, sorted(values))
        self.assertAlmostEqual(values[5], 0.5)      # smoothstep 中点正好 0.5



class MultiScreenFlags(unittest.TestCase):
    """坐标定位：默认走 SetCursorPos（像素精确），raw=True 才走 SendInput 绝对坐标。"""

    def test_move_uses_setcursorpos_by_default(self):
        """默认不产生输入事件，直接用 SetCursorPos 落点（绝对坐标在双屏机上偏 0~3 px）。"""
        with mock.patch.object(I.user32, 'SetCursorPos', return_value=1) as setpos, \
                mock.patch.object(I, '_send') as sent:
            I.move_to(883, 127)
        setpos.assert_called_once_with(883, 127)
        sent.assert_not_called()

    def test_move_falls_back_to_sendinput_when_setcursorpos_fails(self):
        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 3840, 1080)), \
                mock.patch.object(I.user32, 'SetCursorPos', return_value=0), \
                mock.patch.object(I, '_send') as sent:
            I.move_to(883, 127)
        flags = sent.call_args_list[0].args[0].u.mi.dwFlags
        self.assertTrue(flags & I.MOUSEEVENTF_ABSOLUTE)

    def test_move_raw_carries_virtualdesk(self):
        seen = []

        def fake_send(*inputs):
            seen.extend(inputs)

        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 3840, 1080)), \
                mock.patch.object(I, '_send', side_effect=fake_send):
            I.move_to(883, 127, raw=True)
        flags = seen[0].u.mi.dwFlags
        self.assertTrue(flags & I.MOUSEEVENTF_ABSOLUTE)
        self.assertTrue(flags & I.MOUSEEVENTF_VIRTUALDESK)
        self.assertTrue(flags & I.MOUSEEVENTF_MOVE)

    def test_normalize_uses_virtual_width(self):
        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 3840, 1080)):
            nx, _ = I.normalize(883, 127)
        # 还原口径也必须是 宽-1，否则「用宽还是宽-1」这件事在这里被悄悄放过
        self.assertAlmostEqual(nx / 65535 * 3839, 883, delta=1)

    def test_click_puts_cursor_on_point_then_clicks_in_place(self):
        """click 的定位走 move_to；按键事件只带 DOWN/UP，不再夹带坐标。"""
        with mock.patch.object(I, 'virtual_screen', return_value=(0, 0, 3840, 1080)), \
                mock.patch.object(I.user32, 'SetCursorPos', return_value=1) as setpos, \
                mock.patch.object(I, '_send') as sent:
            I.click(2000, 300)
        setpos.assert_called_once_with(2000, 300)
        flags = [e.u.mi.dwFlags for c in sent.call_args_list for e in c.args]
        self.assertIn(I.MOUSEEVENTF_LEFTDOWN, flags)
        self.assertIn(I.MOUSEEVENTF_LEFTUP, flags)
        self.assertTrue(all(not (f & I.MOUSEEVENTF_MOVE) for f in flags))


class HoldParameter(unittest.TestCase):
    def test_hold_sleeps_between_down_and_up(self):
        with mock.patch.object(I.user32, 'SetCursorPos', return_value=1), \
                mock.patch.object(I, '_send') as sent, \
                mock.patch.object(I.time, 'sleep') as slept:
            I.click(10, 10, hold=0.05)
        self.assertEqual(sent.call_count, 2)          # 按下 + 抬起（定位走 SetCursorPos）
        slept.assert_called_once_with(0.05)

    def test_no_hold_is_single_batch(self):
        with mock.patch.object(I.user32, 'SetCursorPos', return_value=1), \
                mock.patch.object(I, '_send') as sent, \
                mock.patch.object(I.time, 'sleep') as slept:
            I.click(10, 10, count=2)
        self.assertEqual(sent.call_count, 1)          # 一批按下抬起
        slept.assert_called_once_with(I.DOUBLE_CLICK_GAP)

    def test_click_center_forwards_hold(self):
        with mock.patch.object(I, 'click') as clicked:
            I.click_center((0, 0, 10, 10), hold=0.05)
        clicked.assert_called_once_with(5, 5, button='left', count=1, hold=0.05)


if __name__ == '__main__':
    unittest.main()
