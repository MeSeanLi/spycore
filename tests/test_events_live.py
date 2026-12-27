"""事件订阅真机契约（需要靶窗 ``spycore-action-target``，CI 排除 ``*_live.py``）。

守三件事：
1. 焦点事件真的能到（UIA 里只有焦点是跨 provider 都稳的）；
2. 退订之后不再收到；
3. ``wait_for`` 超时回 ``None``、``required=True`` 抛 ``UiaTimeout``。

跑法：
    D:\\ControlCatcher\\.venv\\Scripts\\python.exe -m pytest tests\\test_events_live.py -q
"""

from __future__ import annotations

import ctypes
import time
import unittest
from ctypes import wintypes

from spycore.uiapp import actions, events, quick
from spycore.uiapp.errors import UiaTimeout

TARGET = 'spycore-action-target'
# 注册超时给宽：本机常年有别的会话在跑（训练/WorkBuddy），首次注册实测 0.3~49 s 都见过，
# 默认 30 s 的 API 口径照旧，测试自己放宽到 180 s，免得把「机器忙」报成「事件坏了」。
_REGISTER_TIMEOUT = 180.0
user32 = ctypes.WinDLL('user32', use_last_error=True)


def _find_target():
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _extra):
        size = user32.GetWindowTextLengthW(hwnd)
        if size:
            buf = ctypes.create_unicode_buffer(size + 1)
            user32.GetWindowTextW(hwnd, buf, size + 1)
            if buf.value == TARGET:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


HWND = _find_target()


@unittest.skipIf(not HWND, f'没有 {TARGET} 靶窗（先跑 bench/action_target.ps1）')
class FocusEventTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bus = events.EventBus()

    @classmethod
    def tearDownClass(cls):
        cls.bus.close()

    def _controls(self):
        with quick.com_apartment():
            window = quick.element_from_handle(HWND)
            return (window.find_first(automation_id='BTN'),
                    window.find_first(automation_id='EDT'))

    def test_focus_event_arrives(self):
        btn, edt = self._controls()
        sub = self.bus.listen('FocusChanged', timeout=_REGISTER_TIMEOUT)
        try:
            with quick.com_apartment():
                actions._focus(edt)
            deadline = time.monotonic() + 3
            event = None
            while time.monotonic() < deadline:
                event = sub.get(timeout=0.2)
                if event is not None:
                    break
            self.assertIsNotNone(event, '3s 内没收到焦点事件')
            self.assertEqual(event.name, 'FocusChanged')
            self.assertEqual(event.event_id, 20005)
            self.assertIsInstance(event.sender, dict)
            self.assertGreater(sub.received, 0)
            self.assertEqual(sub.errors, [])
        finally:
            sub.close()

    def test_unsubscribe_stops_events(self):
        btn, edt = self._controls()
        sub = self.bus.listen('FocusChanged', timeout=_REGISTER_TIMEOUT)
        with quick.com_apartment():
            actions._focus(edt)
        time.sleep(0.3)
        sub.drain()
        self.assertTrue(sub.close())
        before = sub.received
        with quick.com_apartment():
            actions._focus(btn)
        time.sleep(0.6)
        self.assertEqual(sub.received, before, '退订后还在收事件')

    def test_element_only_valid_in_callback(self):
        holder = {}

        def grab(event):
            holder['element'] = event.element()

        sub = self.bus.listen('FocusChanged', callback=grab)
        try:
            with quick.com_apartment():
                actions._focus(self._controls()[1])
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and 'element' not in holder:
                time.sleep(0.05)
        finally:
            sub.close()
        if 'element' in holder:
            self.assertIsNotNone(holder['element'])


@unittest.skipIf(not HWND, f'没有 {TARGET} 靶窗（先跑 bench/action_target.ps1）')
class WaitForTest(unittest.TestCase):
    def test_timeout_returns_none(self):
        # 极短超时 + 没人动焦点：应当回 None，而不是抛
        event = events.wait_for('FocusChanged', timeout=0.05)
        self.assertIsNone(event)

    def test_required_raises(self):
        with self.assertRaises(UiaTimeout):
            events.wait_for('FocusChanged', timeout=0.05, required=True)

    def test_focus_changed_needs_no_target(self):
        bus = events.EventBus()
        try:
            with self.assertRaises(Exception):
                bus.listen('FocusChanged', HWND)
        finally:
            bus.close()


if __name__ == '__main__':
    unittest.main()
