import unittest

from tickwire.card import service as hardware, scope
from tickwire.program.contracts import idle, sample, skip


class TestCard(unittest.TestCase):
    def setUp(self):
        self.cards = {}
        self.query = {'card': 'a'}
        hardware.initialize(self.cards, {**self.query, 'clock': 0, 'skip': True})
        self.card = self.cards['a']
        self.probe = sample({'channel': 0, 'tick': 3, 'vector': '00'})

    def test_load_is_not_a_physical_effect(self):
        hardware.load(self.card, 'job', [skip(3), self.probe])
        view = hardware.show(self.cards, self.query)
        self.assertEqual((view['clock'], view['loads'], view['pending']), (0, 1, 2))
        self.assertEqual(view['history'], [])
        window = scope.outstanding(self.cards, self.query)
        self.assertEqual(window['pending'][0], skip(3))

    def test_card_samples_at_hardware_clock(self):
        hardware.load(self.card, 'job', [skip(3), self.probe])
        hardware.pulse(self.card, 1)
        self.assertEqual(hardware.show(self.cards, self.query)['clock'], 3)
        events = hardware.pulse(self.card, 1)
        self.assertEqual(events[0]['observation']['tick'], 3)
        self.assertEqual(hardware.show(self.cards, self.query)['pending'], 0)

    def test_rejoin_reports_coast_without_synthesizing_a_sample(self):
        hardware.rejoin(self.cards, {**self.query, 'clock': 5})
        report = hardware.show(self.cards, self.query)
        self.assertEqual(report['clock'], 5)
        self.assertEqual(report['history'], [])
        self.assertEqual(report['events'], [{'op': 'coast', 'start': 0, 'stop': 5}])
        with self.assertRaisesRegex(ValueError, 'earlier clock'):
            hardware.rejoin(self.cards, {**self.query, 'clock': 2})

    def test_busy_and_assigned_cards_refuse_other_loads(self):
        hardware.load(self.card, 'job', [idle()])
        with self.assertRaisesRegex(ValueError, 'current window'):
            hardware.load(self.card, 'job', [idle()])
        hardware.pulse(self.card, 1)
        with self.assertRaisesRegex(ValueError, 'different|another'):
            hardware.load(self.card, 'another', [idle()])
        self.assertEqual(self.card['loads'], 1)

    def test_utilization_clips_wait_and_observed_ticks(self):
        hardware.load(self.card, 'job', [skip(3), self.probe])
        hardware.pulse(self.card, 3)
        hardware.rejoin(self.cards, {**self.query, 'clock': 7})
        view = scope.utilization(self.cards, {**self.query, 'start': 2, 'end': 6})
        self.assertEqual(view['ticks'], {'sample': 1, 'idle': 0, 'skip': 1, 'coast': 2})
        obs = scope.observations(self.cards, {**self.query, 'channel': 0, 'start': 3})
        self.assertEqual(obs['rows'][0]['vector'], '00')

    def test_event_cursor_counts_all_physical_actions(self):
        hardware.load(self.card, 'job', [idle(), idle(), self.probe])
        hardware.pulse(self.card, 3)
        query = {**self.query, 'count': 1, 'op': 'idle'}
        first = scope.events(self.cards, query)
        second = scope.events(self.cards, {**query, 'after': first['next_after']})
        self.assertEqual(first['events'][0]['number'], 1)
        self.assertEqual(second['events'][0]['number'], 2)
        self.assertIsNone(second['next_after'])
