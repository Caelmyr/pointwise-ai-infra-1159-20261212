import unittest

from tickwire.diagnostics import packet
from tickwire.intake import service as capture, index
from tickwire.intake.contracts import MAX_CHUNK, capture_chunk


class TestIntake(unittest.TestCase):
    def setUp(self):
        self.tapes = {}
        self.packet = packet()
        self.first = {'tape': 'r1', 'offset': 0, 'receipt': 'start', 'hex': self.packet.hex()}

    def test_original_receipt_read_after_next_write_and_close(self):
        first = capture.accept(self.tapes, self.first)
        later = {**self.first, 'offset': len(self.packet), 'receipt': 'later'}
        capture.accept(self.tapes, later)
        capture.close(self.tapes, {'tape': 'r1'})
        self.assertEqual(index.receipt(self.tapes, {'tape': 'r1', 'receipt': 'start'}), first)
        self.assertEqual(capture.accept(self.tapes, self.first), first)
        self.assertEqual(capture.inspect(self.tapes, {'tape': 'r1'})['accepted'], 2)

    def test_receipt_conflict_keeps_cursor(self):
        capture.accept(self.tapes, self.first)
        with self.assertRaisesRegex(ValueError, 'already used'):
            capture.accept(self.tapes, {**self.first, 'hex': '00'})
        with self.assertRaisesRegex(ValueError, 'capture tail'):
            capture.accept(self.tapes, {**self.first, 'receipt': 'other'})
        self.assertEqual(capture.tail(self.tapes, {'tape': 'r1'})['offset'], len(self.packet))

    def test_tail_is_diagnosed_once_after_close(self):
        capture.accept(self.tapes, {**self.first, 'hex': self.packet[:-1].hex()})
        self.assertTrue(capture.tail(self.tapes, {'tape': 'r1'})['open_packet'])
        x = capture.close(self.tapes, {'tape': 'r1'})
        self.assertEqual(capture.close(self.tapes, {'tape': 'r1'}), x)
        self.assertEqual(index.intake_report(self.tapes, {'tape': 'r1'})['rejected_by_reason'],
                         {'unterminated packet': 1})
        self.assertFalse(capture.tail(self.tapes, {'tape': 'r1'})['open_packet'])

    def test_export_interleaves_rejects_and_probes(self):
        wire = bytes.fromhex('040a00') + self.packet
        capture.accept(self.tapes, {**self.first, 'hex': wire.hex()})
        anchor = {'tape': 'r1', 'count': 1}
        first = index.contents(self.tapes, anchor)
        second = index.contents(self.tapes, {**anchor, 'after': first['next_after']})
        self.assertEqual(first['rows'][0]['kind'], 'issue')
        self.assertEqual(second['rows'][0]['kind'], 'probe')
        self.assertIsNone(second['next_after'])

    def test_identity_limit_and_byte_type(self):
        invalid = ({'tape': '../tape'}, {'offset': True}, {'hex': '00' * (MAX_CHUNK + 1)}, {'hex': ''})
        for changed in invalid:
            with self.subTest(changed=next(iter(changed))), self.assertRaises(ValueError):
                capture_chunk({**self.first, **changed})

    def test_independent_tapes_and_filtered_listing(self):
        for key in ('r1', 's2', 't3'):
            capture.accept(self.tapes, {**self.first, 'tape': key})
        capture.close(self.tapes, {'tape': 'r1'})
        page = index.list_tapes(self.tapes, {'finished': False, 'count': 1})
        following = index.list_tapes(self.tapes, {'finished': False, 'after': page['next_after']})
        self.assertEqual(page['rows'][0]['tape'], 's2')
        self.assertEqual(following['rows'][0]['tape'], 't3')
