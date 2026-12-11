import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tickwire.console import Console

ROOT = Path(__file__).resolve().parents[1]
ACTIONS = json.loads((ROOT / 'fixtures' / 'actions.json').read_text())


class SparseReplayCase(unittest.TestCase):
    def setUp(self):
        self.work = TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.call = Console(self.work.name).invoke
        for name in ('cut-1', 'cut-2', 'cut-3'):
            cut = ACTIONS[name]
            # A fresh Console per feed simulates restarting the process midway.
            Console(self.work.name).invoke('feed', cut)
        self.call('close', {'tape': 'trace'})
        self.call('order', ACTIONS['assignment'])
        self.pair = ACTIONS['pair']

    def test_cut_order_matches_whole_tape_order(self):
        whole = TemporaryDirectory()
        self.addCleanup(whole.cleanup)
        other = Console(whole.name).invoke
        other('feed', json.loads((ROOT / 'fixtures' / 'sparse-feed.json').read_text()))
        other('close', {'tape': 'trace'})
        sealed = other('order', ACTIONS['assignment'])
        view = self.call('order-view', {'job': 'display'})
        self.assertEqual(view['digest'], sealed['digest'])
        self.assertEqual([(r['tick'], r['vector'], r['span']) for r in view['rows']],
                         [(0, '0007', [0, 13]), (3, '08', [13, 25])])

    def test_legacy_card_delivers_both_samples_at_original_ticks(self):
        self.call('commission', ACTIONS['legacy-card'])
        plan = self.call('run-plan', self.pair)
        self.assertEqual(plan['strategy'], 'legacy')
        self.assertEqual(plan['load_cost'], {'loads': 2, 'instructions': 4, 'final_clock': 4})
        self.call('load', self.pair)
        first = self.call('pulse', {**self.pair, 'receipt': 'a', 'maximum': 3})
        self.assertEqual([o['tick'] for o in first['observations']], [0])
        self.call('load', self.pair)
        second = self.call('pulse', {**self.pair, 'receipt': 'b', 'maximum': 3})
        self.assertEqual([(e['op']) for e in second['events']], ['idle', 'idle', 'sample'])
        self.assertEqual([(o['tick'], o['target']) for o in second['observations']], [(3, 3)])
        report = self.call('run-reconcile', self.pair)
        self.assertEqual(report['mismatches'], 0)
        self.assertEqual([r['status'] for r in report['rows']], ['matched', 'matched'])
        card = self.call('card-view', {'card': 'card-a'})
        self.assertEqual(card['clock'], 4)
        self.assertEqual([h['tick'] for h in card['history']], [0, 3])

    def test_skip_card_compresses_the_order_into_one_load(self):
        self.call('commission', ACTIONS['wide-card'])
        plan = self.call('run-plan', self.pair)
        self.assertEqual(plan['strategy'], 'skip-compressed')
        self.assertEqual(plan['load_cost'], {'loads': 1, 'instructions': 3, 'final_clock': 4})
        self.assertEqual([c['op'] for c in plan['window']['commands']],
                         ['sample', 'skip', 'sample'])
        self.call('load', self.pair)
        receipt = self.call('pulse', {**self.pair, 'receipt': 'once', 'maximum': 3})
        self.assertEqual(receipt['status'], 'done')
        self.assertEqual([(e['op'], e['start'], e['stop']) for e in receipt['events']],
                         [('sample', 0, 1), ('skip', 1, 3), ('sample', 3, 4)])
        self.assertEqual([(o['tick'], o['target']) for o in receipt['observations']],
                         [(0, 0), (3, 3)])
        self.assertEqual(self.call('run-reconcile', self.pair)['mismatches'], 0)

    def test_load_preview_is_not_an_execution(self):
        self.call('commission', ACTIONS['wide-card'])
        plan = self.call('run-plan', self.pair)
        self.assertEqual(plan['loads'], 0)
        self.assertEqual(self.call('card-view', {'card': 'card-a'})['history'], [])
        with self.assertRaisesRegex(ValueError, 'load a window'):
            self.call('pulse', {**self.pair, 'receipt': 'x', 'maximum': 1})

    def test_empty_ticks_never_become_samples(self):
        self.call('commission', ACTIONS['wide-card'])
        self.call('load', self.pair)
        self.call('pulse', {**self.pair, 'receipt': 'x', 'maximum': 3})
        history = self.call('card-view', {'card': 'card-a'})['history']
        self.assertEqual(len(history), 2)
        self.assertTrue(all(row['tick'] == row['target'] for row in history))

    def test_coast_invalidates_tail_but_second_sample_still_lands_on_tick_three(self):
        self.call('commission', ACTIONS['wide-card'])
        self.call('load', self.pair)
        first = self.call('pulse', ACTIONS['pulse-first'])
        self.assertEqual([o['tick'] for o in first['observations']], [0])
        rejoin = self.call('run-rejoin', {**self.pair, 'clock': 2})
        self.assertEqual(rejoin['invalidated_tail'],
                         [{'op': 'skip', 'ticks': 2},
                          {'op': 'sample', 'channel': 5, 'vector': '08', 'target': 3}])
        self.assertEqual(rejoin['missed_targets'], [])
        self.assertIsNone(self.call('card-buffer', {'card': 'card-a'})['load'])
        # The original receipt reads back unchanged and never re-fires.
        self.assertEqual(self.call('pulse', ACTIONS['pulse-first']), first)
        self.assertEqual(len(self.call('card-view', {'card': 'card-a'})['history']), 1)
        resume_plan = self.call('run-plan', self.pair)
        self.assertEqual([c['op'] for c in resume_plan['window']['commands']],
                         ['idle', 'sample'])
        self.call('load', self.pair)
        resumed = self.call('pulse', {**self.pair, 'receipt': 'resumed', 'maximum': 3})
        self.assertEqual([(o['tick'], o['target']) for o in resumed['observations']], [(3, 3)])
        self.assertEqual(self.call('run-reconcile', self.pair)['mismatches'], 0)

    def test_rejoin_past_target_halts_and_never_sends_later_samples(self):
        second = TemporaryDirectory()
        self.addCleanup(second.cleanup)
        call = Console(second.name).invoke
        for name in ('cut-1', 'cut-2', 'cut-3'):
            call('feed', ACTIONS[name])
        call('close', {'tape': 'trace'})
        call('order', ACTIONS['assignment'])
        call('commission', ACTIONS['wide-card'])
        call('load', self.pair)
        call('pulse', ACTIONS['pulse-first'])
        report = call('run-rejoin', {**self.pair, 'clock': 4})
        self.assertEqual(report['status'], 'halted-missed-target')
        self.assertEqual(report['missed_targets'], [3])
        self.assertEqual(call('run-view', self.pair)['status'], 'halted-missed-target')
        with self.assertRaisesRegex(ValueError, 'missed target tick 3'):
            call('load', self.pair)
        with self.assertRaisesRegex(ValueError, 'halted'):
            call('pulse', {**self.pair, 'receipt': 'late', 'maximum': 3})
        history = call('card-view', {'card': 'card-a'})['history']
        self.assertEqual([h['tick'] for h in history], [0])

    def test_earlier_clock_reports_are_rejected(self):
        self.call('commission', ACTIONS['wide-card'])
        self.call('load', self.pair)
        self.call('pulse', ACTIONS['pulse-first'])
        self.call('run-rejoin', {**self.pair, 'clock': 2})
        with self.assertRaisesRegex(ValueError, 'earlier clock'):
            self.call('run-rejoin', {**self.pair, 'clock': 1})

    def test_same_clock_rejoin_keeps_the_outstanding_window(self):
        self.call('commission', ACTIONS['wide-card'])
        self.call('load', self.pair)
        self.call('pulse', ACTIONS['pulse-first'])
        report = self.call('run-rejoin', {**self.pair, 'clock': 1})
        self.assertEqual(report['invalidated_tail'], [])
        self.assertEqual(report['status'], 'loaded')
        self.assertIsNotNone(self.call('card-buffer', {'card': 'card-a'})['load'])

    def test_done_order_refuses_further_loads_without_false_events(self):
        self.call('commission', ACTIONS['wide-card'])
        self.call('load', self.pair)
        self.call('pulse', {**self.pair, 'receipt': 'x', 'maximum': 3})
        tail = self.call('load', self.pair)
        self.assertEqual(tail['status'], 'done')
        self.assertEqual(self.call('run-view', self.pair)['status'], 'done')
        self.assertEqual(len(self.call('card-view', {'card': 'card-a'})['history']), 2)
        self.assertEqual(self.call('verify', {})['status'], 'ok')

    def test_legacy_card_refuses_a_gap_it_cannot_idle_across(self):
        from tickwire.wire.contracts import body_for, encode_blocks
        wire = encode_blocks(body_for(2, 10, 'ab')).hex()
        self.call('feed', {'tape': 'far', 'receipt': 'r', 'offset': 0, 'hex': wire})
        self.call('close', {'tape': 'far'})
        self.call('order', {'job': 'far', 'tape': 'far'})
        self.call('commission', {'card': 'slow', 'slots': 3, 'skip': False})
        plan = self.call('run-plan', {'job': 'far', 'card': 'slow'})
        self.assertIsNone(plan['load_cost'])
        self.assertIn('skip-capable card', plan['refusal'])
        with self.assertRaisesRegex(ValueError, 'idle at most 3 ticks'):
            self.call('load', {'job': 'far', 'card': 'slow'})
        # A skip-capable card reaches the same target without any refusal.
        self.call('commission', {'card': 'fast', 'slots': 3, 'skip': True})
        capable = self.call('run-plan', {'job': 'far', 'card': 'fast'})
        self.assertIsNone(capable['refusal'])
        self.assertEqual(capable['load_cost']['loads'], 1)


if __name__ == '__main__':
    unittest.main()
