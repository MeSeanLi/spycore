"""事件订阅的离线契约：名字表、队列语义、回调隔离、参数校验。

这里**不碰 COM**：只守「不管事件从哪来，Subscription 的语义必须是这套」。
真机投递在 ``tests/test_events_live.py``（需要靶窗，CI 不跑）。
"""

from __future__ import annotations

import unittest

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


if __name__ == '__main__':
    unittest.main()
