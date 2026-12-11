import itertools
import json
from pathlib import Path
import unittest

from tickwire.wire.contracts import body_for, encode_blocks
from tickwire.wire.service import TapeCursor, end_of_tape, read_prefix, scan

ROOT = Path(__file__).resolve().parents[1]
ACTIONS = json.loads((ROOT / 'fixtures' / 'actions.json').read_text())
WHOLE = json.loads((ROOT / 'fixtures' / 'sparse-feed.json').read_text())


def cut_feed(chunks, close_tape=True):
    checkpoint = TapeCursor().export()
    frames, issues = [], []
    for chunk in chunks:
        cursor = TapeCursor.restore(checkpoint)
        accepted, rejected = read_prefix(cursor, chunk)
        checkpoint = cursor.export()
        frames.extend(accepted)
        issues.extend(rejected)
    closing = end_of_tape(checkpoint) if close_tape else []
    issues.extend(closing)
    return frames, issues, TapeCursor.restore(checkpoint)


class TestCutPersistence(unittest.TestCase):
    def setUp(self):
        self.tape = bytes.fromhex(WHOLE['hex'])
        self.cuts = [bytes.fromhex(ACTIONS[name]['hex']) for name in ('cut-1', 'cut-2', 'cut-3')]
        self.assertEqual(b''.join(self.cuts), self.tape)

    def test_three_cuts_match_the_whole_tape(self):
        whole_frames, whole_issues, _ = cut_feed([self.tape])
        cut_frames, cut_issues, cursor = cut_feed(self.cuts)
        self.assertEqual(whole_issues, [])
        self.assertEqual(cut_issues, [])
        self.assertEqual(cut_frames, whole_frames)
        self.assertEqual(cursor.offset, len(self.tape))
        self.assertEqual(cursor.start, len(self.tape))
        self.assertEqual([(f['channel'], f['tick'], f['vector']) for f in cut_frames],
                         [(4, 0, '0007'), (5, 3, '08')])
        self.assertEqual([f['span'] for f in cut_frames], [[0, 13], [13, 25]])
        # The whole-tape view must carry the identical signed payload.
        self.assertEqual(whole_frames[0]['vector'], cut_frames[0]['vector'])

    def test_first_sample_keeps_its_valid_zero_byte(self):
        frames, _, _ = cut_feed(self.cuts)
        self.assertEqual(frames[0]['vector'], '0007')
        self.assertTrue(frames[0]['vector'].startswith('00'))

    def test_every_single_byte_cut_pattern_matches_whole_tape(self):
        expected_ticks = [0, 3]
        for left, right in itertools.combinations(range(1, len(self.tape)), 2):
            with self.subTest(left=left, right=right):
                frames, issues, _ = cut_feed([self.tape[:left],
                                              self.tape[left:right],
                                              self.tape[right:]])
                self.assertEqual([f['tick'] for f in frames], expected_ticks)
                self.assertEqual(issues, [])
                self.assertEqual([f['span'] for f in frames], [[0, 13], [13, 25]])

    def test_cut_right_after_a_block_code_and_before_separator(self):
        # cut-1 ends immediately after the first block (03 01 04); cut-3 starts
        # with the separator of frame one, so an empty (zero-length) block run
        # must not be confused with a frame.
        frames, issues, _ = cut_feed(self.cuts)
        self.assertEqual(len(frames), 2)
        self.assertEqual(issues, [])

    def test_empty_separators_between_frames_are_not_published(self):
        tape = b'\x00\x00' + self.tape + b'\x00'
        frames, issues, _ = cut_feed([tape])
        self.assertEqual(issues, [])
        self.assertEqual([f['tick'] for f in frames], [0, 3])
        self.assertEqual([f['span'] for f in frames], [[2, 15], [15, 27]])

    def test_bad_frame_keeps_original_span_and_next_frame_recovers(self):
        good = encode_blocks(body_for(7, 9, 'ab'))
        damaged = bytearray(good)
        damaged[-2] ^= 1  # corrupt the CRC while keeping the frame length
        tape = bytes(damaged) + good
        frames, issues, _ = cut_feed([tape[:2], tape[2:]])
        self.assertEqual(issues[0]['span'], [0, len(damaged)])
        self.assertEqual(issues[0]['reason'], 'packet checksum mismatch')
        self.assertEqual([f['tick'] for f in frames], [9])
        self.assertEqual(frames[0]['span'], [len(damaged), len(tape)])

    def test_truncated_block_is_rejected_at_its_separator_then_recovers(self):
        good = encode_blocks(body_for(7, 9, 'ab'))
        bad = b'\x05\x02\x03'  # code promises five bytes, separator arrives early
        tape = bad + b'\x00' + good
        frames, issues, _ = cut_feed([tape[:2], tape[2:]])
        self.assertEqual(issues[0]['span'], [0, len(bad) + 1])
        self.assertEqual(issues[0]['reason'], 'short zero-separated block')
        self.assertEqual([f['tick'] for f in frames], [9])
        self.assertEqual(frames[0]['span'], [len(bad) + 1, len(tape)])

    def test_unterminated_tail_is_a_damaged_record_at_close(self):
        frames, issues, cursor = cut_feed([self.tape], close_tape=False)
        self.assertEqual([f['tick'] for f in frames], [0, 3])
        read_prefix(cursor, b'\x02\x11')
        closing = end_of_tape(cursor.export())
        self.assertEqual(closing, [{'span': [len(self.tape), len(self.tape) + 2],
                                    'reason': 'unterminated packet'}])

    def test_multiblock_frame_restores_implicit_zeroes_under_every_cut(self):
        packet = encode_blocks(body_for(4, 0, '000700'))
        for point in range(1, len(packet) - 1):  # the final byte is the separator
            with self.subTest(point=point):
                frames, issues, _ = cut_feed([packet[:point], packet[point:]])
                self.assertEqual(len(frames), 1)
                self.assertEqual(frames[0]['vector'], '000700')
                self.assertEqual(issues, [])

    def test_scan_restart_at_complete_block_boundary_keeps_prefix(self):
        # The legacy shim discarded a prefix that ended on a complete block.
        state = TapeCursor().export()
        state, frames, issues = scan(state, self.cuts[0])
        self.assertEqual((frames, issues), ([], []))
        self.assertEqual(state['prefix'], self.cuts[0].hex())
        state, frames, issues = scan(state, self.cuts[1])
        self.assertEqual((frames, issues), ([], []))
        state, frames, issues = scan(state, self.cuts[2])
        self.assertEqual([f['tick'] for f in frames], [0, 3])
        self.assertEqual(issues, [])


if __name__ == '__main__':
    unittest.main()
