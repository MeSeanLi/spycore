"""DPI 钉住的快路：已知不必钉的线程不再 set/restore 一对调用。

背景（2026-12-27，同进程交替 A/B）：``Element.rect`` 比老包慢 10~13%。三处成本
被削掉：``ctypes`` 的 argtypes 从「每次调用都配」改成「import 时配一次」；
明知线程已感知还硬 pin 一次改成先问一句；以及 0.4.0 追加的**全屏 96 DPI 快路**
（全是 96 时系统根本不虚拟化坐标，钉上下文纯属白花钱）。

这里钉住这些事（都不依赖机器负载）：

1. 已感知线程上进入 ``physical_coords()``：``_token is None``，且上下文没被改写；
2. 「该钉」的场景确实钉住，退出后回到原值；
3. 全屏 96 DPI 时跳过钉住，且这是**按 2 秒 TTL 缓存**的结论；
4. 本库自己的 pin/restore/refresh 会正确维护每线程的感知缓存（refresh 同时清缩放缓存）；
5. 快路不许改语义：``rect`` 与裸读 ``CurrentBoundingRectangle`` 一致；
6. **多屏混合缩放**（如 ``[96, 120]``）必须关掉快路、该钉就钉；
7. 缩放采样判不出来（空表）时保守关快路。
"""
from __future__ import annotations

import ctypes
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from spycore.uiapp import quick, screen   # noqa: E402

HAS_API = screen._SET_CTX is not None and screen._GET_CTX is not None \
    and screen._ARE_EQUAL is not None


class DpiFastPathTest(unittest.TestCase):

    def setUp(self):
        screen._TLS.aware = None
        screen._scale_all_96[0] = None
        screen._scale_all_96[1] = 0.0

    def test_already_aware_thread_takes_fast_path(self):
        if not HAS_API:
            self.skipTest('本机没有 DPI 上下文 API')
        with mock.patch.object(screen, '_monitors_all_96', return_value=False):
            with quick.com_apartment():
                before = screen._GET_CTX()
                screen._SET_CTX(screen._TARGET_CTX)      # 钉成 per-monitor v2
                try:
                    screen.refresh_thread_dpi_state()
                    self.assertTrue(screen._at_target_context())
                    guard = screen.physical_coords()
                    with guard:
                        self.assertIsNone(guard._token, '已感知线程不该再 pin 一次')
                    self.assertTrue(screen._at_target_context())
                finally:
                    screen._SET_CTX(before)
                    screen.refresh_thread_dpi_state()

    def test_unaware_thread_pins_and_restores(self):
        if not HAS_API:
            self.skipTest('本机没有 DPI 上下文 API')
        with mock.patch.object(screen, '_monitors_all_96', return_value=False):
            with quick.com_apartment():
                saved = screen._SET_CTX(screen._TARGET_CTX)
                try:
                    # 退回 UNAWARE（-1），制造「该钉」的场景
                    screen._SET_CTX(ctypes.c_void_p(-1))
                    screen.refresh_thread_dpi_state()
                    self.assertFalse(screen._at_target_context(),
                                     'UNAWARE 不该被判成已感知')
                    guard = screen.physical_coords()
                    with guard:
                        self.assertIsNotNone(guard._token, '未感知线程必须真的钉住')
                        self.assertTrue(screen._at_target_context())
                    screen.refresh_thread_dpi_state()
                    self.assertFalse(screen._at_target_context(),
                                     '退出必须还原回 UNAWARE')
                finally:
                    screen._SET_CTX(saved)
                    screen.refresh_thread_dpi_state()

    def test_all_96_skips_pinning(self):
        """全屏 96 DPI：不感知的线程也不该被钉——系统不会虚拟化，钉了只是白花时间。"""
        if not HAS_API:
            self.skipTest('本机没有 DPI 上下文 API')
        with mock.patch.object(screen, '_monitors_all_96', return_value=True):
            with quick.com_apartment():
                saved = screen._SET_CTX(screen._TARGET_CTX)
                try:
                    screen._SET_CTX(ctypes.c_void_p(-1))       # UNAWARE
                    screen.refresh_thread_dpi_state()
                    self.assertTrue(screen._at_target_context(),
                                    '全屏 96 时该走快路（返回「已在目标上下文」）')
                    guard = screen.physical_coords()
                    with guard:
                        self.assertIsNone(guard._token, '全屏 96 时不该 pin')
                finally:
                    screen._SET_CTX(saved)
                    screen.refresh_thread_dpi_state()

    def test_scale_scan_is_cached(self):
        """全屏 DPI 扫描按 2 秒 TTL 缓存：连续调用只扫一次，过期后重扫。"""
        calls = []

        def fake_scan():
            calls.append(1)
            return [96, 96]

        with mock.patch.object(screen, '_scan_monitors_dpi', fake_scan):
            self.assertTrue(screen._monitors_all_96())
            self.assertTrue(screen._monitors_all_96())
            self.assertEqual(len(calls), 1, '2 秒内的连续调用不该重复扫')
            screen._scale_all_96[1] = 0.0                  # 假装过期
            self.assertTrue(screen._monitors_all_96())
            self.assertEqual(len(calls), 2, '过期后必须重扫')

    def test_mixed_scale_disables_fast_path(self):
        """一块 100%、一块 125%：快路必须关掉，不感知线程必须真的钉住。"""
        if not HAS_API:
            self.skipTest('本机没有 DPI 上下文 API')
        with mock.patch.object(screen, '_scan_monitors_dpi',
                               return_value=[96, 120]):
            screen.refresh_thread_dpi_state()
            self.assertFalse(screen._monitors_all_96(),
                             '[96,120] 不该被判成全 96')
            with quick.com_apartment():
                saved = screen._SET_CTX(screen._TARGET_CTX)
                try:
                    screen._SET_CTX(ctypes.c_void_p(-1))       # UNAWARE
                    screen.refresh_thread_dpi_state()
                    self.assertFalse(screen._at_target_context(),
                                     '混合缩放时 UNAWARE 线程不该走快路')
                    guard = screen.physical_coords()
                    with guard:
                        self.assertIsNotNone(guard._token,
                                             '混合缩放时必须真的钉住，否则坐标被虚拟化')
                    # 钉一次之后本线程缓存住结论：稳态不再重复问系统
                    screen._TLS.aware = None                # restore 已清，改成手动模拟稳态
                    self.assertFalse(screen._at_target_context())
                finally:
                    screen._SET_CTX(saved)
                    screen.refresh_thread_dpi_state()

    def test_unknown_scale_is_conservative(self):
        """一块屏都问不到 DPI（Win7/枚举失败）：保守关快路，宁慢不错。"""
        with mock.patch.object(screen, '_scan_monitors_dpi', return_value=[]):
            screen.refresh_thread_dpi_state()
            self.assertFalse(screen._monitors_all_96())

    def test_monitor_dpis_reports_every_display(self):
        """``monitor_dpis()`` 能报出每块屏的 DPI——混合缩放场景的诊断入口。"""
        dpis = screen.monitor_dpis()
        if not dpis:
            self.skipTest('本机读不到显示器 DPI（Win7 或 shcore 缺失）')
        self.assertTrue(all(isinstance(v, int) and v > 0 for v in dpis), dpis)

    def test_refresh_clears_scale_cache(self):
        """``refresh_thread_dpi_state()`` 也要清缩放缓存：改完缩放立刻生效，不等 TTL。"""
        screen._scale_all_96[0] = True
        screen._scale_all_96[1] = 1.0
        screen.refresh_thread_dpi_state()
        self.assertIsNone(screen._scale_all_96[0])
        self.assertEqual(screen._scale_all_96[1], 0.0)

    def test_pin_and_restore_maintain_thread_cache(self):
        if not HAS_API:
            self.skipTest('本机没有 DPI 上下文 API')
        with quick.com_apartment():
            token = screen.pin_thread_dpi_awareness()
            try:
                self.assertIs(screen._TLS.aware, True, 'pin 之后缓存应记为「已感知」')
            finally:
                screen.restore_thread_dpi_awareness(token)
            self.assertIsNone(screen._TLS.aware, 'restore 之后缓存应清空（重新问系统）')

    def test_refresh_clears_thread_cache(self):
        screen._TLS.aware = True
        screen.refresh_thread_dpi_state()
        self.assertIsNone(screen._TLS.aware)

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
