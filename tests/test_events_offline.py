"""事件订阅的离线契约：名字表、队列语义、回调隔离、参数校验、预热与超时改写。

这里**不碰 COM**：只守「不管事件从哪来，Subscription 的语义必须是这套」。
真机投递在 ``tests/test_events_live.py``（需要靶窗，CI 不跑）。
"""

from __future__ import annotations

import unittest
from unittest import mock

from spycore.uiapp import events
from spycore.uiapp.errors import UiaError


class EventIdTest(unittest.TestCase):
    def test_known_names_match_uia_constants(self):
        # 与 UIAutomationClient.h 对齐的几项（抄错一位就等于等错事件）
        self.assertEqual(events.event_id_of('Invoke'), 20009)
        self.assertEqual(events.event_id_of('FocusChanged'), 20005)
        self.assertEqual(events.event_id_of('StructureChanged'), 20002)
        self.assertEqual(events.event_id_of('AutomationPropertyChanged'), 20004)
        self.assertEqual(events.event_id_of('WindowOpened'), 20016)
        self.assertEqual(events.event_id_of('WindowClosed'), 20017)
        self.assertEqual(events.event_id_of('TextChanged'), 20015)

    def test_aliases_and_case(self):
        for alias in ('focus', 'Focus', 'focuschanged', 'FOCUS_CHANGED'):
            self.assertEqual(events.event_id_of(alias), 20005, alias)
        self.assertEqual(events.event_id_of('invoked'), 20009)
        self.assertEqual(events.event_id_of('click'), 20009)
        self.assertEqual(events.event_id_of('property'), 20004)

    def test_int_passthrough(self):
        self.assertEqual(events.event_id_of(20009), 20009)
        self.assertEqual(events.event_id_of(99999), 99999)

    def test_unknown_name_lists_options(self):
        with self.assertRaises(UiaError) as info:
            events.event_id_of('Invok')
        text = str(info.exception)
        self.assertIn('Invok', text)
        self.assertIn('Invoke', text)          # 可用名要列出来，不然等于没报

    def test_empty_name_rejected(self):
        with self.assertRaises(UiaError):
            events.event_id_of('   ')

    def test_name_of_unknown_id(self):
        self.assertEqual(events.event_name_of(20009), 'Invoke')
        self.assertEqual(events.event_name_of(99999), 'Event99999')


class EventObjectTest(unittest.TestCase):
    def test_fields_and_repr(self):
        sender = {'name': 'BTN', 'automation_id': 'BTN'}
        event = events.Event(20009, 'Invoke', sender, {'x': 1})
        self.assertEqual(event.event_id, 20009)
        self.assertEqual(event.name, 'Invoke')
        self.assertEqual(event.sender['automation_id'], 'BTN')
        self.assertEqual(event.data, {'x': 1})
        self.assertIn('Invoke', repr(event))
        self.assertIn('BTN', repr(event))

    def test_element_is_opt_in(self):
        event = events.Event(20005, 'FocusChanged', {})
        self.assertIsNone(event.element())


class SubscriptionQueueTest(unittest.TestCase):
    def _make(self, **kwargs):
        return events.Subscription(20005, 'FocusChanged', **kwargs)

    def _event(self, name='FocusChanged', event_id=20005):
        return events.Event(event_id, name, {'name': 'x'})

    def test_deliver_and_get(self):
        sub = self._make()
        sub._deliver(self._event())
        self.assertEqual(sub.received, 1)
        got = sub.get(timeout=0.1)
        self.assertIsNotNone(got)
        self.assertIsNone(sub.get(timeout=0.05))     # 超时回 None，不抛

    def test_drain_empties_queue(self):
        sub = self._make()
        for _ in range(3):
            sub._deliver(self._event())
        self.assertEqual(len(sub.drain()), 3)
        self.assertEqual(sub.drain(), [])
        self.assertEqual(sub.received, 3)            # 计数不因取走而清零

    def test_maxsize_drops_oldest(self):
        sub = self._make(maxsize=2)
        for index in range(4):
            sub._deliver(events.Event(20005, 'FocusChanged', {'name': str(index)}))
        self.assertEqual(sub.dropped, 2)
        left = sub.drain()
        self.assertEqual([item.sender['name'] for item in left], ['2', '3'])

    def test_callback_error_does_not_lose_event(self):
        def bad(_event):
            raise RuntimeError('回调炸了')

        sub = self._make(callback=bad)
        sub._deliver(self._event())
        self.assertIsNotNone(sub.get(timeout=0.1))   # 事件照样入队
        self.assertTrue(sub.errors)
        self.assertIn('回调炸了', sub.errors[0])

    def test_callback_receives_event(self):
        seen = []
        sub = self._make(callback=seen.append)
        event = self._event()
        sub._deliver(event)
        self.assertEqual(seen, [event])

    def test_close_is_idempotent_without_bus(self):
        sub = self._make()
        self.assertTrue(sub.close())
        self.assertTrue(sub.close())
        self.assertTrue(sub.closed)

    def test_negative_timeout_rejected(self):
        with self.assertRaises(ValueError):
            self._make().get(timeout=-1)


class ParameterTest(unittest.TestCase):
    def test_scope_names(self):
        self.assertIsNone(events._scope_value(None))
        self.assertEqual(events._scope_value('subtree'), 7)
        self.assertEqual(events._scope_value('children'), 2)
        self.assertEqual(events._scope_value(4), 4)
        with self.assertRaises(UiaError):
            events._scope_value('everything')

    def test_property_ids(self):
        from spycore.uiapp.props import PROPERTY_IDS
        self.assertIsNone(events._property_ids(None))
        self.assertEqual(events._property_ids(['name']), [PROPERTY_IDS['name']])
        mixed = events._property_ids(['name', 30005])
        self.assertEqual(mixed, [PROPERTY_IDS['name'], 30005])
        with self.assertRaises(UiaError):
            events._property_ids(['Name'])           # 大写不接受，报可用名

    def test_target_spec_int_and_none(self):
        self.assertIsNone(events._target_spec(None))
        spec = events._target_spec(1234)
        self.assertEqual(spec['hwnd'], 1234)

    def test_target_spec_from_element_like(self):
        class Fake:
            native_window_handle = 4321
            automation_id = 'BTN'
            name = '确定'
            control_type = 50000

        spec = events._target_spec(Fake())
        self.assertEqual(spec['hwnd'], 4321)
        self.assertEqual(spec['automation_id'], 'BTN')
        self.assertEqual(spec['name'], '确定')
        self.assertEqual(spec['control_type'], 50000)

    def test_target_spec_requires_handle(self):
        class NoHandle:
            native_window_handle = 0

        with self.assertRaises(UiaError):
            events._target_spec(NoHandle())


class PublicSurfaceTest(unittest.TestCase):
    def test_uiapp_exports(self):
        import spycore.uiapp as uiapp
        for name in ('Event', 'EventBus', 'Subscription', 'wait_for', 'event_id_of'):
            self.assertTrue(hasattr(uiapp, name), name)

    def test_event_ids_cover_specials(self):
        for name in ('FocusChanged', 'StructureChanged', 'AutomationPropertyChanged'):
            self.assertIn(name, events._SPECIAL_KIND)

    def test_structure_change_names(self):
        self.assertEqual(events.STRUCTURE_CHANGES[0], 'ChildAdded')
        self.assertEqual(events.STRUCTURE_CHANGES[4], 'SubtreeCreated')


class PrewarmSurface(unittest.TestCase):
    """prewarm 是公开入口（0.2.32 补进 __all__，WorkBuddy D05 点名过）。"""

    def test_in_dunder_all(self):
        from spycore.uiapp import events
        self.assertIn('prewarm', events.__all__)

    def test_callable_and_returns_float(self):
        from spycore.uiapp import events
        self.assertTrue(callable(events.prewarm))
        self.assertEqual(events.prewarm.__defaults__, (120.0,))


if __name__ == '__main__':
    unittest.main()


class RegistrationTimeoutTest(unittest.TestCase):
    """注册超时必须告诉用户「为什么慢」和「怎么办」。"""

    def _bus_with_timeout(self):
        bus = events.EventBus.__new__(events.EventBus)      # 不起线程、不碰 COM
        thread = mock.Mock()
        thread.is_alive.return_value = True
        bus._thread = thread
        bus._error = None

        def submit(fn, timeout=30.0):
            raise TimeoutError()

        bus._submit = submit
        return bus

    def test_bare_timeout_becomes_uiaerror_with_hint(self):
        bus = self._bus_with_timeout()
        with self.assertRaises(UiaError) as info:
            bus.listen('focus', None, timeout=0.01)
        text = str(info.exception)
        self.assertIn('未返回', text)
        self.assertIn('prewarm', text)          # 指引必须有名有姓，不能只报个超时
        self.assertIn('76', text)               # 真机见过的最差值要写出来

    def test_other_errors_pass_through_unchanged(self):
        bus = self._bus_with_timeout()

        def submit(fn, timeout=30.0):
            raise UiaError('别的错', op='events')

        bus._submit = submit
        with self.assertRaises(UiaError) as info:
            bus.listen('focus', None)
        self.assertIn('别的错', str(info.exception))


class PrewarmTest(unittest.TestCase):
    def setUp(self):
        self._saved = list(events._PREWARM)
        events._PREWARM.clear()

    def tearDown(self):
        events._PREWARM.clear()
        events._PREWARM.extend(self._saved)

    def test_prewarm_registers_once_then_returns_cached(self):
        made = []

        class FakeSub:
            def close(self):
                made.append('closed')

        class FakeBus:
            def __init__(self, *, ready_timeout=30.0):
                made.append(ready_timeout)
                self.closed = False

            def listen(self, *args, **kwargs):
                return FakeSub()

            def close(self):
                self.closed = True
                made.append('bus-closed')

        with mock.patch.object(events, 'EventBus', FakeBus):
            first = events.prewarm(timeout=7.5)
            second = events.prewarm()
        self.assertEqual(made.count(7.5), 1)          # 只建一次总线
        self.assertEqual(made.count('closed'), 1)
        self.assertEqual(made.count('bus-closed'), 1)
        self.assertEqual(first, second)               # 重复调只返回上次记账

    def test_prewarm_failure_propagates_and_does_not_cache(self):
        class Boom:
            def __init__(self, **_kwargs):
                raise UiaError('线程没起来', op='events')

        with mock.patch.object(events, 'EventBus', Boom):
            with self.assertRaises(UiaError):
                events.prewarm()
        self.assertEqual(events._PREWARM, [])
