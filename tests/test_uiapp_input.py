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
            self.assertEqual(I.normalize(960, 540), (32768, 32768))

    def test_negative_origin_screen_is_offset(self):
        """副屏在主屏左边（原点 -1920）时，点 (0,0) 必须落在虚拟屏里，不能跑到主屏。"""
        with mock.patch.object(I, 'virtual_screen', return_value=(-1920, 0, 3840, 1080)):
            nx, ny = I.normalize(-1920, 0)
            self.assertEqual(nx, 0)
            self.assertEqual(ny, 0)
            # 主屏左上角 (0,0) 应该在虚拟屏的正中
            nx, ny = I.normalize(0, 0)
            self.assertAlmostEqual(nx, 32768, delta=2)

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


if __name__ == '__main__':
    unittest.main()
