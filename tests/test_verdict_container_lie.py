# -*- coding: utf-8 -*-
"""裁决容器谎言降级：链上 off=True 祖先零矩形 → 不判死，降为未知。

2026-12-06 实测（Edge 新标签页 / MSN 中国页）：Chromium 网页框架把
可视根容器 ``GroupControl aid='root'`` 报成 IsOffscreen=True 且
rect=(0,0,0,0)（缓存与 live 双确认），而其子级全部带着真实矩形在屏上
—— 旧口径「链上任一确定隐藏 → 整支 SHADOW」把 7 万多个真控件全灰
（用户实锤截图）。降级规则：矩形证据存在且零面积 → 容器谎言，只判
UNKNOWN；真隐藏（有矩形，哪怕错位）维持 SHADOW；矩形证据缺席
（离线快照）维持原口径 —— 任务管理器夹具不因此改变。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spycore import verdict


def make_index(rects, max_up=64, hidden=(3,)):
    """0 窗 → 1 Web内容 → 2 文档 → 3 root(谎) → 4 链接。

    off：``hidden`` 里的节点确定隐藏，其余全可见；rects 提供每节点
    矩形或 None（rect_of 缺席）。
    """
    parent = {1: 0, 2: 1, 3: 2, 4: 3}
    off = {n: n in hidden for n in range(5)}
    return verdict.VerdictIndex(
        parent_of=lambda n: parent.get(n),
        children_of=lambda n: [],
        iter_nodes=lambda: iter(range(5)),
        type_of=lambda n: ('WindowControl', 'PaneControl', 'DocumentControl',
                           'GroupControl', 'HyperlinkControl')[n],
        name_of=lambda n: ('主窗口', 'Web 内容', 'MSN', 'root', '链接')[n],
        off_of=lambda n: off.get(n),
        rect_of=(lambda n: rects.get(n)) if rects is not None else None)


ZERO = (0, 0, 0, 0)
REAL_RECT = (100, 100, 400, 300)


class ContainerLieGuard(unittest.TestCase):
    def test_zero_rect_liar_descendants_become_unknown(self):
        """off=True 祖先零矩形（Chromium 实测形状）→ 其整支不再灰显。"""
        rects = {0: REAL_RECT, 1: REAL_RECT, 2: REAL_RECT, 3: ZERO,
                 4: REAL_RECT}
        idx = make_index(rects)
        self.assertIs(idx.state(4), verdict.UNKNOWN)
        self.assertIs(idx.state(3), verdict.UNKNOWN)
        self.assertIs(idx.state(2), verdict.REAL)

    def test_zero_rect_liar_row_itself_not_shadow(self):
        """谎言节点自己也不再标 [镜像]（is_shadow False）。"""
        idx = make_index({3: ZERO})
        self.assertFalse(idx.is_shadow(3))
        self.assertFalse(idx.is_shadow(4))

    def test_rect_evidence_absent_keeps_shadow(self):
        """矩形证据缺席（离线快照/缺列）→ 原口径 SHADOW，夹具不变形。"""
        idx = make_index(None)
        self.assertIs(idx.state(4), verdict.SHADOW)
        self.assertIs(idx.state(3), verdict.SHADOW)

    def test_positive_rect_hidden_keeps_shadow(self):
        """真隐藏祖先（矩形有面积，哪怕错位）→ 维持 SHADOW。"""
        idx = make_index({3: (10, 10, 50, 50), 4: REAL_RECT})
        self.assertIs(idx.state(4), verdict.SHADOW)

    def test_liar_does_not_mask_genuine_hidden_above(self):
        """链上更高处还有真隐藏（有矩形）→ 仍判 SHADOW，谎言不洗白。"""
        rects = {0: REAL_RECT, 1: (10, 10, 50, 50), 2: REAL_RECT, 3: ZERO,
                 4: REAL_RECT}
        idx = make_index(rects, hidden=(1, 3))
        self.assertIs(idx.state(4), verdict.SHADOW)
        self.assertIs(idx.state(1), verdict.SHADOW)

    def test_state_cache_consistent(self):
        """同一节点重复裁决结果一致（缓存不漂）。"""
        idx = make_index({3: ZERO})
        first = idx.state(4)
        for _ in range(3):
            self.assertIs(idx.state(4), first)


if __name__ == '__main__':
    unittest.main()
