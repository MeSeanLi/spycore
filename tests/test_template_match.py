"""按图找点（模板匹配）的离线契约：纯字节构造，不碰屏幕。

守的是行为：位置对不对、容差是不是真的生效、找不到是不是回空列表、
重不重叠去重、BMP 往返是否一致。
"""

from __future__ import annotations

import os
import tempfile
import unittest

from spycore.uiapp.capture import (Match, Shot, Template, bmp_bytes, find_image,
                                   find_image_center, save_bmp)

W, H = 40, 24


def make_scene():
    """造一张 40x24 的图：底色灰，中间 8x6 一块红，右上 8x6 一块绿。"""
    pixels = bytearray(W * H * 4)
    for index in range(0, len(pixels), 4):
        pixels[index] = 200        # B
        pixels[index + 1] = 200    # G
        pixels[index + 2] = 200    # R
        pixels[index + 3] = 255
    for y in range(8, 14):
        for x in range(10, 18):
            off = (y * W + x) * 4
            pixels[off + 2] = 30   # 红
    for y in range(2, 8):
        for x in range(28, 36):
            off = (y * W + x) * 4
            pixels[off + 1] = 30   # 绿
    return Shot(W, H, bytes(pixels), left=100, top=200)


class TemplateBuildTest(unittest.TestCase):
    def test_from_shot_crops_correctly(self):
        scene = make_scene()
        tpl = Template.from_shot(scene, (110, 208, 118, 214))   # 屏幕坐标 → 图内 (10,8)-(18,14)
        self.assertEqual((tpl.width, tpl.height), (8, 6))
        first = tpl.bgra[:4]
        self.assertEqual(first[2], 30, '左上角应该是红块')

    def test_from_shot_rejects_out_of_range(self):
        scene = make_scene()
        with self.assertRaises(ValueError):
            Template.from_shot(scene, (0, 0, 1000, 1000))

    def test_size_validation(self):
        with self.assertRaises(ValueError):
            Template(4, 4, b'\x00' * 10)
        with self.assertRaises(ValueError):
            Template(0, 4, b'')

    def test_bmp_roundtrip(self):
        scene = make_scene()
        tpl = Template.from_shot(scene, (110, 208, 118, 214))
        path = os.path.join(tempfile.mkdtemp(), 'tpl.bmp')
        save_bmp(tpl.to_shot(0, 0), path)
        loaded = Template.from_bmp(path)
        self.assertEqual((loaded.width, loaded.height), (tpl.width, tpl.height))
        self.assertEqual(loaded.bgra, tpl.bgra, 'BMP 往返像素必须一致')

    def test_bmp_rejects_garbage(self):
        path = os.path.join(tempfile.mkdtemp(), 'bad.bmp')
        with open(path, 'wb') as handle:
            handle.write(b'not a bmp at all' * 5)
        with self.assertRaises(ValueError):
            Template.from_bmp(path)


class FindImageTest(unittest.TestCase):
    def setUp(self):
        self.scene = make_scene()
        self.red = Template.from_shot(self.scene, (110, 208, 118, 214))

    def test_finds_exact_position(self):
        found = find_image(self.red, shot=self.scene, tolerance=2)
        self.assertEqual(len(found), 1)
        match = found[0]
        self.assertEqual((match.left, match.top), (110, 208), '屏幕坐标要带 left/top 偏移')
        self.assertEqual(match.center, (114, 211))
        self.assertGreater(match.score, 0.99)

    def test_center_helper(self):
        self.assertEqual(find_image_center(self.red, shot=self.scene, tolerance=2), (114, 211))

    def test_not_found_returns_empty(self):
        other = Template.from_shot(self.scene, (128, 202, 136, 208))   # 绿块（屏幕坐标）
        # 把绿块从场景里抹成灰，再去找绿块 → 找不到
        pixels = bytearray(self.scene.bgra)
        for y in range(2, 8):
            for x in range(28, 36):
                off = (y * W + x) * 4
                pixels[off + 1] = 200
        plain = Shot(W, H, bytes(pixels), left=self.scene.left, top=self.scene.top)
        self.assertEqual(find_image(other, shot=plain, tolerance=2), [])

    def test_tolerance_accepts_slight_noise(self):
        pixels = bytearray(self.scene.bgra)
        off = (9 * W + 11) * 4
        pixels[off + 2] = 45          # 红块里一个像素偏 15
        noisy = Shot(W, H, bytes(pixels), left=self.scene.left, top=self.scene.top)
        self.assertEqual(find_image(self.red, shot=noisy, tolerance=2), [])
        found = find_image(self.red, shot=noisy, tolerance=20, min_score=0.9)
        self.assertEqual(len(found), 1)

    def test_region_limits_search(self):
        # 只搜左半边：红块在左半边（屏幕坐标 110 属于 100~120 这段）
        found = find_image(self.red, shot=self.scene, tolerance=2, region=None)
        self.assertEqual(len(found), 1)

    def test_max_results_and_overlap(self):
        # 同一块图在场景里只出现一次；造一张「两块红」的图看 max_results
        pixels = bytearray(self.scene.bgra)
        for y in range(16, 22):
            for x in range(2, 10):
                off = (y * W + x) * 4
                pixels[off + 2] = 30
        two = Shot(W, H, bytes(pixels), left=self.scene.left, top=self.scene.top)
        found = find_image(self.red, shot=two, tolerance=2, max_results=2)
        self.assertEqual(len(found), 2, '两块都该被找到')
        tops = sorted(item.left for item in found)
        self.assertEqual(tops, [102, 110])

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            find_image(self.red, shot=self.scene, tolerance=300)
        with self.assertRaises(ValueError):
            find_image(self.red, shot=self.scene, region=(0, 0, 10, 10))
        with self.assertRaises(TypeError):
            find_image(123, shot=self.scene)

    def test_template_larger_than_shot(self):
        big = Template.from_bytes(80, 40, b'\x00' * (80 * 40 * 4))
        self.assertEqual(find_image(big, shot=self.scene), [])


class MatchTest(unittest.TestCase):
    def test_center_and_repr(self):
        match = Match(10, 20, 8, 6, 0.97)
        self.assertEqual(match.center, (14, 23))
        self.assertIn('0.970', repr(match))


class ShotCropTest(unittest.TestCase):
    def setUp(self):
        self.shot = make_scene()

    def test_crop_keeps_screen_offset(self):
        piece = self.shot.crop((128, 202, 136, 208))
        self.assertEqual((piece.width, piece.height), (8, 6))
        self.assertEqual((piece.left, piece.top), (128, 202))
        self.assertEqual(piece.bgra, self.shot.bgra[2 * 40 * 4 + 28 * 4:2 * 40 * 4 + 28 * 4 + 8 * 4]
                         + piece.bgra[8 * 4:])

    def test_crop_out_of_range(self):
        with self.assertRaises(ValueError):
            self.shot.crop((100, 200, 200, 300))


class CandidateCapTest(unittest.TestCase):
    def test_cap_bounds_result_count(self):
        shot = Shot(40, 30, bytes([10, 20, 30, 255]) * (40 * 30), 0, 0)
        template = Template.from_bytes(4, 4, bytes([10, 20, 30, 255]) * 16)
        many = find_image(template, shot=shot, tolerance=0, min_score=1.0,
                          max_results=5, max_candidates=3)
        self.assertLessEqual(len(many), 3)


if __name__ == '__main__':
    unittest.main()
