import itertools
from tempfile import TemporaryDirectory
import unittest

from tickwire.console import Console
from tickwire.diagnostics import ingest, packet
from tickwire.program.commissioning import idle_budget, interval
from tickwire.wire.contracts import MAX_BODY, body_for, encode_blocks
from tickwire.wire.service import TapeCursor, read_prefix


class TestWorkflow(unittest.TestCase):
    def setUp(self):
        self.work = TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.call = Console(self.work.name).invoke

    def test_compared_ticks_report_model_vector_unchanged(self):
        wire = packet(2, 0, '00aaff') + packet(7, 3, '0099')
        capture = ingest(self.call, 'sparse', wire)
        self.assertEqual(capture['accepted'], 2)
        self.call('order', {'tape': 'sparse', 'job': 'x'})
        rows = self.call('order-view', {'job': 'x'})['rows']
        self.assertEqual([(r['tick'], r['vector']) for r in rows], [(0, '00aaff'), (3, '0099')])
        self.assertEqual(self.call('order-source', {'job': 'x', 'offset': rows[1]['span'][0]})['tick'], 3)
        self.assertIsNone(self.call('order-source', {'job': 'x', 'offset': len(wire)})['tick'])

    def test_inner_parser_persists_raw_suffix_across_every_two_cut_pattern(self):
        first = packet(0, 0, '0007')
        tape = first + b'\x04\x03\x00' + packet(8, 17, '00')
        expected = ([0, 17], [[len(first), len(first) + 3]])
        cuts = range(1, len(tape))
        for left, right in itertools.combinations(cuts, 2):
            with self.subTest(left=left, right=right):
                cursor = TapeCursor()
                probes, errors = [], []
                for chunk in (tape[:left], tape[left:right], tape[right:]):
                    cursor = TapeCursor.restore(cursor.export())
                    accepted, bad = read_prefix(cursor, chunk)
                    probes.extend(accepted)
                    errors.extend(bad)
                self.assertEqual(([p['tick'] for p in probes], [issue['span'] for issue in errors]), expected)

    def test_largest_vector_still_retains_first_and_last_zero(self):
        vector = '00' + 'af' * (MAX_BODY - 11) + '00'
        tape = encode_blocks(body_for(31, 65535, vector))
        result = self.call('decode', {'hex': tape.hex()})
        self.assertEqual(result['probe'], {'channel': 31, 'tick': 65535, 'vector': vector})
        self.assertEqual(result['encoded_bytes'], len(tape) - 1)
        with self.assertRaisesRegex(ValueError, 'vector must be'):
            body_for(0, 0, vector + '00')

    def test_idle_capacity_matches_preview_on_exact_and_leftover_spans(self):
        for elapsed in (0, 1, 2, 255, 256, 510, 511):
            for skip in (False, True):
                with self.subTest(elapsed=elapsed, skip=skip):
                    opts = {'clock': 5, 'end': 5 + elapsed, 'slots': 2, 'skip': skip}
                    budget = idle_budget(opts)
                    view = interval(opts)
                    self.assertEqual(view['complete'], budget['minimum_loads'] <= 1)
                    self.assertLessEqual(view['stop'], opts['end'])
                    self.assertLessEqual(len(view['commands']), opts['slots'])

    def test_duplicate_order_request_leaves_original_timeline_and_revision(self):
        ingest(self.call, 'saved', packet(2, 0, 'ff'))
        job = {'job': 'immutable', 'tape': 'saved'}
        first = self.call('order', job)
        audit = self.call('trail', {})
        self.assertEqual(self.call('order', job), first)
        self.assertEqual(self.call('trail', {}), audit)
        with self.assertRaisesRegex(ValueError, 'another selector'):
            self.call('order', {**job, 'last': 1})
        self.assertEqual(self.call('trail', {}), audit)
        self.assertEqual(self.call('verify', {})['status'], 'ok')

    def test_out_of_order_capture_request_does_not_move_working_tape(self):
        raw = packet()
        first = {'tape': 'offline', 'offset': 0, 'receipt': 'x', 'hex': raw[:2].hex()}
        executed = self.call('feed', first)
        self.assertTrue(executed['open_packet'])
        bad = {**first, 'offset': 4, 'receipt': 'y', 'hex': raw[4:].hex()}
        with self.assertRaisesRegex(ValueError, 'capture tail'):
            self.call('feed', bad)
        self.call = Console(self.work.name).invoke
        self.assertEqual(self.call('feed', first), executed)
        finished = self.call('feed', {**bad, 'offset': 2, 'hex': raw[2:].hex()})
        self.assertEqual(finished['accepted'], 1)
        self.assertFalse(finished['open_packet'])
        self.assertEqual(self.call('intake-report', {'tape': 'offline'})['receipts'], 2)

    def test_single_probe_source_map_locates_virtual_and_literal_vector_bytes(self):
        wire = packet(2, 0, '00ff00')
        result = self.call('vector-origin', {'hex': wire.hex()})
        self.assertEqual(result['probe']['vector'], '00ff00')
        self.assertEqual([r['index'] for r in result['origins']], [0, 1, 2])
        self.assertEqual(wire[result['origins'][1]['source']], 255)
        for index in (0, 2):
            origin = result['origins'][index]
            self.assertNotIn('source', origin)
            self.assertGreater(wire[origin['implicit_before']], 0)

    def test_duplicate_vector_at_same_tick_preserves_original_captured_span(self):
        first = packet(4, 0, '0007')
        wire = first + packet(7, 3, '09') + first
        ingest(self.call, 'repeats', wire)
        self.call('order', {'job': 'once', 'tape': 'repeats'})
        order = self.call('order-view', {'job': 'once'})
        report = self.call('order-coverage', {'job': 'once'})
        self.assertEqual(order['rows'][0]['span'], [0, len(first)])
        self.assertEqual(report['repeated'], [[len(wire) - len(first), len(wire)]])
        self.assertEqual(report['selected'], 2)

    def test_empty_or_malformed_transport_never_contributes_to_order_gaps(self):
        wire = b'\x00\x00\x05\xa2\x00' + packet(4, 2, '07') + packet(7, 6, '0009')
        ingest(self.call, 'noisy', wire)
        self.call('order', {'job': 'quiet', 'tape': 'noisy'})
        self.assertEqual(self.call('order-gaps', {'job': 'quiet'})['intervals'], [[3, 6]])
        capture = self.call('inspect', {'tape': 'noisy'})
        self.assertEqual(capture['issues'][0]['span'], [2, 5])
        self.assertEqual(capture['frames'][0]['span'][0], 5)
        report = self.call('order-coverage', {'job': 'quiet'})
        self.assertEqual(report['rejected'], 1)

    def test_end_of_device_clock_valid_last_probe_then_no_other_effect(self):
        ingest(self.call, 'end', packet(31, 65535, 'ff00'))
        self.call('order', {'job': 'last', 'tape': 'end'})
        self.call('commission', {'card': 'last', 'clock': 65535, 'slots': 1})
        pair = {'job': 'last', 'card': 'last'}
        load = self.call('load', pair)
        self.assertEqual(load['window']['stop'], 65536)
        receipt = {**pair, 'receipt': 'edge', 'maximum': 1}
        result = self.call('pulse', receipt)
        self.assertEqual(result['observations'][0]['tick'], 65535)
        self.assertEqual(self.call('pulse', receipt), result)
        self.assertEqual(self.call('load', pair)['status'], 'done')
        self.assertEqual(self.call('card-view', {'card': 'last'})['clock'], 65536)

    def test_integer_zero_values_remain_present_in_probe_signature_and_receipt(self):
        ingest(self.call, 'zeros', packet(0, 0, '00'))
        result = self.call('order', {'job': 'zero', 'tape': 'zeros'})
        self.assertEqual(result['profile']['bytes'], 1)
        self.call('commission', {'card': 'zero', 'slots': 1})
        pair = {'job': 'zero', 'card': 'zero'}
        self.call('load', pair)
        receipt = self.call('pulse', {**pair, 'receipt': 'zero', 'maximum': 1})
        row = receipt['observations'][0]
        self.assertEqual((row['channel'], row['tick'], row['vector']), (0, 0, '00'))
        self.assertEqual(self.call('run-reconcile', pair)['mismatches'], 0)

    def test_oversized_body_does_not_poison_the_next_sealed_order(self):
        damaged = b'\x01' * 115 + b'\x00'
        sample = packet(4, 3, 'a0')
        capture = ingest(self.call, 'invalid-prefix', damaged + sample)
        self.assertEqual((capture['accepted'], capture['rejected']), (1, 1))
        key = {'job': 'prefix', 'tape': 'invalid-prefix'}
        order = self.call('order', key)
        rows = self.call('order-view', {'job': order['job']})['rows']
        self.assertEqual(rows, [{'channel': 4, 'tick': 3, 'vector': 'a0',
                                 'span': [len(damaged), len(damaged + sample)]}])
        source = self.call('order-source', {'job': order['job'], 'offset': len(damaged)})
        self.assertEqual(source['tick'], 3)
        export = self.call('tape-export', {'tape': key['tape'], 'kind': 'issue'})
        self.assertEqual(export['rows'][0]['span'], [0, len(damaged)])
        self.assertEqual(self.call('verify', {})['status'], 'ok')
