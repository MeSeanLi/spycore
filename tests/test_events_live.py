"""事件订阅真机契约（需要靶窗 ``spycore-action-target``，CI 排除 ``*_live.py``）。

守三件事：
1. 焦点事件真的能到（UIA 里只有焦点是跨 provider 都稳的）；
2. 退订之后不再收到；
3. ``wait_for`` 超时回 ``None``、``required=True`` 抛 ``UiaTimeout``。

两条环境纪律（0.2.33 补，都是踩过假红才加的）：
- **窗口每次重找**：模块导入时记下的 HWND 会被别的用例/会话关掉，拿死句柄断言会报
  `'NoneType' has no attribute ...`，那是环境不在，不是包的缺陷；
- **先把靶窗弄到前台**：焦点事件要有真焦点切换。后台进程 `SetFocus` 抢不到前台时
  `_focus()` 是空操作，事件当然不来 —— 抢不到就 skip，不报红。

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


def _bring_foreground(hwnd) -> bool:
    """把窗口弄到前台；后台进程直接 SetForegroundWindow 常被前台锁挡住，用附加输入试一次。"""
    if user32.GetForegroundWindow() == hwnd:
        return True
    user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    if user32.GetForegroundWindow() == hwnd:
        return True
    fg = user32.GetForegroundWindow()
    cur = ctypes.windll.kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(fg, None)
    attached = False
    if other and other != cur:
        attached = bool(user32.AttachThreadInput(cur, other, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(cur, other, False)
    return user32.GetForegroundWindow() == hwnd


def _target_or_skip(test):
    hwnd = _find_target()
    if not hwnd:
        test.skipTest(f'靶窗 {TARGET} 不在了（先跑 bench/action_target.ps1）')
    return hwnd


def _focused_target_or_skip(test):
    hwnd = _target_or_skip(test)
    if not _bring_foreground(hwnd):
        test.skipTest('抢不到前台焦点（后台进程 + 前台锁），焦点事件无法触发')
    return hwnd


class FocusPoker:
    """本进程内两个 tk 窗口交替抢焦点，用来造**真**焦点切换。

    为什么不直接前台抢靶窗：命令行/后台进程常被前台锁挡住，`SetFocus` 变空操作，
    测试就成了"环境不具备"的假红。自己进程里造窗口最稳。

    两条纪律（0.2.33 补，踩过才加的）：
    - 窗口必须在**创建它的那条线程**里销毁，否则 `_default_root` 被换掉，
      后面别的 tkinter 用例（如 GCS 配置对话框）会报 `image "pyimageNN" does not exist`；
    - 用完 `close()` 要等线程真正退出再走。
    """

    def __init__(self):
        import threading
        import tkinter as tk

        self.state = {'stop': False, 'closed': False, 'error': None, 'done': False}
        state = self.state

        def run():
            try:
                a = tk.Tk()
                a.title('spycore-focus-poker')
                a.geometry('200x80+60+60')
                b = tk.Toplevel(a)
                b.title('spycore-focus-poker-b')
                b.geometry('200x80+300+60')
                state['tk'] = a

                def tick(i=[0]):
                    if state['closed']:
                        a.quit()                        # 回到 mainloop 外面再销毁
                        return
                    if not state['stop']:
                        try:
                            (b if i[0] % 2 == 0 else a).focus_force()
                        except Exception:               # noqa: BLE001 - 窗口没了就算了
                            pass
                        i[0] += 1
                    a.after(300, tick)

                a.after(200, tick)
                a.mainloop()
                a.destroy()                             # 创建线程里销毁：不污染 TK 默认根
            except Exception as exc:                    # noqa: BLE001
                state['error'] = repr(exc)
            finally:
                state['done'] = True

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        time.sleep(0.6)

    def poke(self, seconds=3.0):
        """敲一段时间。"""
        self.state['stop'] = False
        time.sleep(seconds)
        self.state['stop'] = True

    def close(self):
        self.state['closed'] = True
        self.thread.join(10)
        return self.state['done']


class FocusEventTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bus = events.EventBus()
        cls.poker = FocusPoker()
        if cls.poker.state['error']:
            raise unittest.SkipTest(f'本进程造不出 tk 窗口：{cls.poker.state["error"]}')

    @classmethod
    def tearDownClass(cls):
        cls.poker.close()
        cls.bus.close()

    def _controls(self, hwnd):
        with quick.com_apartment():
            window = quick.element_from_handle(hwnd)
            if window is None:
                self.skipTest('靶窗元素取不到（窗口刚失效）')
            return (window.find_first(automation_id='BTN'),
                    window.find_first(automation_id='EDT'))

    def _await(self, sub, seconds=5.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            event = sub.get(timeout=0.2)
            if event is not None:
                return event
        return None

    def test_focus_event_arrives(self):
        sub = self.bus.listen('FocusChanged', timeout=_REGISTER_TIMEOUT)
        try:
            event = self._await(sub)
            self.assertIsNotNone(event, '5s 内没收到焦点事件')
            self.assertEqual(event.name, 'FocusChanged')
            self.assertEqual(event.event_id, 20005)
            self.assertIsInstance(event.sender, dict)
            self.assertGreater(sub.received, 0)
            self.assertEqual(sub.errors, [])
        finally:
            sub.close()

    # ---------------------------------------------------- 0.2.34：异步注册
    def test_listen_nowait_returns_immediately(self):
        started = time.monotonic()
        pending = self.bus.listen_nowait('FocusChanged')
        spent_ms = (time.monotonic() - started) * 1000
        try:
            # 本机注册实测可到 240 s，所以这里只验「没等」：真等的话这条必然被拖住
            self.assertLess(spent_ms, 100.0, f'listen_nowait 把调用线程等了 {spent_ms:.0f} ms')
            self.assertIsNone(pending.subscription, '还没 wait 就先给了订阅？')
            sub = pending.wait(timeout=_REGISTER_TIMEOUT)
            self.assertIs(pending.subscription, sub, 'wait 前后不是同一个订阅')
            self.assertTrue(pending.done)
            self.assertIsNotNone(self._await(sub), '注册完成后 5s 内没收到焦点事件')
        finally:
            pending.cancel()

    def test_listen_nowait_and_sync_both_receive(self):
        """同一总线上同步订阅 + 异步订阅并存，互不干扰。"""
        sync_sub = self.bus.listen('FocusChanged', timeout=_REGISTER_TIMEOUT)
        pending = self.bus.listen_nowait('FocusChanged')
        try:
            async_sub = pending.wait(timeout=_REGISTER_TIMEOUT)
            self.assertIsNotNone(self._await(sync_sub), '同步订阅没收到')
            self.assertIsNotNone(self._await(async_sub), '异步订阅没收到')
        finally:
            pending.cancel()
            sync_sub.close()

    def test_listen_nowait_cancel_before_ready(self):
        """注册还在路上就放弃：不抛、不留下未注销的 handler。"""
        pending = self.bus.listen_nowait('FocusChanged')
        self.assertTrue(pending.cancel())
        sub = pending.wait(timeout=_REGISTER_TIMEOUT)
        self.assertTrue(sub.closed, 'cancel 之后 wait 回来的订阅应当已关闭')

    def test_listen_nowait_bad_args_raise_immediately(self):
        """参数错在返回前就抛（不排队、不等），免得异步注册把错藏到 wait 里。"""
        with self.assertRaises(events.UiaError if hasattr(events, 'UiaError') else Exception):
            self.bus.listen_nowait('FocusChanged', target=1234)

    def test_unsubscribe_stops_events(self):
        sub = self.bus.listen('FocusChanged', timeout=_REGISTER_TIMEOUT)
        first = self._await(sub)
        self.assertIsNotNone(first, '先得收到一条才能验退订')
        sub.drain()
        self.assertTrue(sub.close())
        before = sub.received
        self.poker.poke(1.5)
        self.assertEqual(sub.received, before, '退订后还在收事件')

    def test_element_only_valid_in_callback(self):
        holder = {}

        def grab(event):
            holder['element'] = event.element()

        sub = self.bus.listen('FocusChanged', callback=grab)
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and 'element' not in holder:
                time.sleep(0.05)
        finally:
            sub.close()
        self.assertIn('element', holder, '回调没被叫到')
        self.assertIsNotNone(holder['element'])

    def test_focus_via_element_focus_pattern(self):
        """UIA 的 SetFocus 路径（要前台，抢不到就 skip，不算缺陷）。"""
        hwnd = _focused_target_or_skip(self)
        _btn, edt = self._controls(hwnd)
        if edt is None:
            self.skipTest('没找到 EDT')
        sub = self.bus.listen('FocusChanged', timeout=_REGISTER_TIMEOUT)
        try:
            with quick.com_apartment():
                actions._focus(edt)
            self.assertIsNotNone(self._await(sub, 3.0), 'UIA SetFocus 后没收到焦点事件')
        finally:
            sub.close()


class WaitForTest(unittest.TestCase):
    def test_timeout_returns_none(self):
        # 极短超时 + 噪音全过滤：应当回 None，而不是抛
        event = events.wait_for('FocusChanged', timeout=0.05, predicate=lambda _e: False)
        self.assertIsNone(event)

    def test_required_raises(self):
        # 用「永远为假」的 predicate 把噪音事件全部过滤掉，这样超时是确定的：
        # 本机常年有别的 AI 在动窗口，焦点随时可能真的变一次，不加过滤这条会假红。
        with self.assertRaises(UiaTimeout):
            events.wait_for('FocusChanged', timeout=0.05, required=True,
                            predicate=lambda _e: False)

    def test_focus_changed_needs_no_target(self):
        hwnd = _target_or_skip(self)
        bus = events.EventBus()
        try:
            with self.assertRaises(Exception):
                bus.listen('FocusChanged', hwnd)
        finally:
            bus.close()


if __name__ == '__main__':
    unittest.main()
