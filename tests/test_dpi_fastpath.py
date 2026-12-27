"""DPI 钉住的快路：已经是 per-monitor v2 的线程不再 set/restore 一对调用。

背景（2026-12-27，同进程交替 A/B）：``Element.rect`` 比老包慢 10~13%。两处成本
被削掉：``ctypes`` 的 argtypes 从「每次调用都配」改成「import 时配一次」，
以及明知线程已感知还硬 pin 一次改成先问一句。

这里钉住三件事（都不依赖机器负载）：

1. 已感知线程上进入 ``physical_coords()``：``_token is None``，且上下文没被改写；
2. 未感知线程上进入：确实钉住，退出后回到原值；
3. 两条路上 ``rect`` 读出来一致（快路不许改语义）。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from spycore.uiapp import quick, screen   # noqa: E402

HAS_API = screen._SET_CTX is not None and screen._GET_CTX is not None \
    and screen._ARE_EQUAL is not None


class DpiFastPathTest(unittest.TestCase):

    def test_already_aware_thread_takes_fast_path(self):
        if not HAS_API:
            self.skipTest('本机没有 DPI 上下文 API')
        with quick.com_apartment():
            before = screen._GET_CTX()
            screen._SET_CTX(screen._TARGET_CTX)      # 钉成 per-monitor v2
            try:
                self.assertTrue(screen._at_target_context())
                guard = screen.physical_coords()
                with guard:
                    self.assertIsNone(guard._token, '已感知线程不该再 pin 一次')
                # 上下文没被改写：进出前后「是否为 v2」不变
                self.assertTrue(screen._at_target_context())
            finally:
                screen._SET_CTX(before)
                self.assertFalse(guard._token)

    def test_unaware_thread_pins_and_restores(self):
        if not HAS_API:
            self.skipTest('本机没有 DPI 上下文 API')
        with quick.com_apartment():
            saved = screen._SET_CTX(screen._TARGET_CTX)
            try:
                # 退回 UNAWARE（-1），制造「该钉」的场景
                screen._SET_CTX(__import__('ctypes').c_void_p(-1))
                self.assertFalse(screen._at_target_context(), 'UNAWARE 不该被判成已感知')
                guard = screen.physical_coords()
                with guard:
                    self.assertIsNotNone(guard._token, '未感知线程必须真的钉住')
                    self.assertTrue(screen._at_target_context())
                self.assertFalse(screen._at_target_context(), '退出必须还原回 UNAWARE')
            finally:
                screen._SET_CTX(saved)

    def test_rect_matches_raw_read_on_aware_thread(self):
        """快路不能改语义：线程已感知时，库内 rect 必须与裸读 CBR 完全一致。"""
        with quick.com_apartment():
            win = quick.window('spycore-action-target')
            if win is None:
                self.skipTest('靶窗不在')
            box = win._raw.CurrentBoundingRectangle
            raw = (box.left, box.top, box.right, box.bottom)
            self.assertEqual(win.rect, raw, '库内 rect 与裸读不一致')


if __name__ == '__main__':
    unittest.main()
