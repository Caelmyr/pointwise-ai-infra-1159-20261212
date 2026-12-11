from tempfile import TemporaryDirectory
import unittest

from tickwire.console import Console
from tickwire.diagnostics import ingest, packet


class TestReplay(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.call = Console(self.directory.name).invoke
        ingest(self.call, 'session', packet() + packet(5, 1, '08') + packet(6, 2, 'ff'))
        self.call('order', {'job': 'deploy', 'tape': 'session'})
        self.call('commission', {'card': 'r', 'slots': 2})
        self.pair = {'job': 'deploy', 'card': 'r'}

    def pulse(self, receipt, maximum=2):
        return self.call('pulse', {**self.pair, 'receipt': receipt, 'maximum': maximum})

    def test_contiguous_workload_delivers_actual_samples(self):
        load = self.call('load', self.pair)
        self.assertEqual(load['confirmed'], 0)
        first = self.pulse('p1')
        self.assertEqual([o['tick'] for o in first['observations']], [0, 1])
        self.call('load', self.pair)
        final = self.pulse('p2')
        self.assertEqual(final['status'], 'done')
        self.assertEqual(final['observations'][0]['tick'], 2)
        self.assertEqual(self.call('run-prefix', self.pair)['matching_prefix'], 3)

    def test_partial_window_and_restart_preserve_original_pulse(self):
        self.call('load', self.pair)
        first = self.pulse('p1', 1)
        self.call = Console(self.directory.name).invoke
        self.assertEqual(self.pulse('p1', 1), first)
        self.assertEqual(self.call('load', self.pair)['loads'], 1)
        second = self.pulse('p2', 1)
        self.assertEqual(second['observations'][0]['tick'], 1)
        signed = self.call('run-receipts', self.pair)
        self.assertEqual(signed['signed_count'], signed['effect_count'])

    def test_same_receipt_different_parameters_rejected(self):
        self.call('load', self.pair)
        self.pulse('p1', 1)
        with self.assertRaisesRegex(ValueError, 'different maximum'):
            self.pulse('p1', 2)
        self.assertEqual(self.call('run-view', self.pair)['confirmed'], 1)

    def test_bound_card_cannot_switch_work_order(self):
        self.call('load', self.pair)
        self.call('order', {'job': 'other', 'tape': 'session', 'first': 2})
        with self.assertRaisesRegex(ValueError, 'different sealed'):
            self.call('load', {**self.pair, 'job': 'other'})
        self.assertEqual(self.call('run-view', self.pair)['loads'], 1)

    def test_reconcile_before_and_after_production_pulse(self):
        self.assertEqual(self.call('run-pending', self.pair)['first_unconfirmed'], 0)
        self.call('load', self.pair)
        self.pulse('p1', 1)
        self.assertEqual(self.call('run-pending', self.pair)['first_unconfirmed'], 1)
        result = self.call('run-reconcile', self.pair)
        self.assertEqual([r['status'] for r in result['rows']], ['matched', 'awaiting', 'awaiting'])
        stored = self.call('pulse-receipt', {**self.pair, 'receipt': 'p1'})
        self.assertEqual(stored['confirmed'], 1)

    def test_pulse_requires_an_active_window(self):
        with self.assertRaisesRegex(ValueError, 'load a window'):
            self.pulse('p1')
        self.assertEqual(self.call('inventory', {})['pulse_receipts'], 0)
