import unittest

from tickwire.wire.contracts import MAX_BODY, MAX_ENCODED, body_for, decode_body, encode_blocks, parse_hex
from tickwire.wire.reference import decode_with_layout, explain
from tickwire.wire.service import TapeCursor, end_of_tape, read_prefix, scan, unpack_packet


class TestWire(unittest.TestCase):
    def setUp(self):
        self.body = body_for(4, 0, '000700')
        self.packet = encode_blocks(self.body)
        self.empty = TapeCursor().export()

    def test_implicit_zeroes_and_literal_count(self):
        observed = decode_with_layout({'hex': self.packet.hex()})
        self.assertEqual(observed['probe'], {'tick': 0, 'channel': 4, 'vector': '000700'})
        self.assertGreaterEqual(observed['implicit_zeroes'], 4)
        self.assertEqual(observed['implicit_zeroes'] + observed['literal_bytes'], len(self.body))
        self.assertFalse(explain(self.packet.hex())['blocks'][-1]['zero_before_next'])

    def test_reports_original_wire_span_not_decoded_size(self):
        state, frames, issues = scan(self.empty, b'\x00\x00' + self.packet + self.packet)
        self.assertEqual(issues, [])
        width = len(self.packet)
        self.assertEqual([row['span'] for row in frames], [[2, width + 2], [width + 2, width * 2 + 2]])
        self.assertEqual(state['prefix'], '')
        self.assertEqual(state['offset'], width * 2 + 2)

    def test_rejects_crc_and_recovers(self):
        wrong = self.body[:-1] + bytes([self.body[-1] ^ 1])
        damaged = encode_blocks(wrong)
        _, frames, issues = scan(self.empty, damaged + self.packet)
        self.assertEqual(len(frames), 1)
        self.assertEqual(issues, [{'span': [0, len(damaged)], 'reason': 'packet checksum mismatch'}])

    def test_oversize_discards_and_recovers(self):
        head = b'\x01' * (MAX_ENCODED + 12)
        state, frames, issues = scan(self.empty, head)
        self.assertEqual((frames, issues), ([], []))
        self.assertTrue(state['overflow'])
        self.assertEqual(state['prefix'], '')
        _, frames, issues = scan(state, b'\x00' + self.packet)
        self.assertEqual(issues[0]['span'], [0, len(head) + 1])
        self.assertEqual(frames[0]['vector'], '000700')

    def test_does_not_publish_before_separator(self):
        state, frames, issues = scan(self.empty, self.packet[:-1])
        self.assertEqual((frames, issues), ([], []))
        self.assertEqual(end_of_tape(state)[0]['span'], [0, len(self.packet) - 1])
        done, frames, issues = scan(state, b'\x00')
        self.assertEqual(done['start'], len(self.packet))
        self.assertEqual(len(frames), 1)
        self.assertEqual(issues, [])

    def test_literal_fragment_intake_can_resume_inside_run(self):
        cursor = TapeCursor()
        frames, issues = read_prefix(cursor, self.packet[:2])
        self.assertEqual((frames, issues), ([], []))
        restored = TapeCursor.restore(cursor.export())
        frames, issues = read_prefix(restored, self.packet[2:])
        self.assertEqual(frames[0]['channel'], 4)
        self.assertEqual(issues, [])

    def test_invalid_fields_and_malformed_count(self):
        for data in ('ab cd', 'f', [], 'ff' * (MAX_BODY + 1)):
            with self.subTest(data=data), self.assertRaises(ValueError):
                parse_hex(data, maximum=MAX_BODY, label='probe')
        with self.assertRaisesRegex(ValueError, 'short zero'):
            unpack_packet(b'\x04\x11')
        with self.assertRaisesRegex(ValueError, 'version'):
            decode_body(b'\x02' + self.body[1:])
