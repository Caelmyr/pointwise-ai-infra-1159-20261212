import unittest

from tickwire.program.contracts import idle, sample, skip, ticks_for
from tickwire.replay.planning import gap_commands, load_cost, window_for


def row(tick, channel=4, vector='08'):
    return {'tick': tick, 'channel': channel, 'vector': vector, 'span': [0, 1]}


class TestPlanning(unittest.TestCase):
    def test_legacy_filler_is_one_idle_per_empty_tick(self):
        self.assertEqual(gap_commands(3, False), [idle(), idle(), idle()])
        self.assertEqual(gap_commands(0, False), [])

    def test_skip_filler_compresses_gaps_and_keeps_residual_tick(self):
        self.assertEqual(gap_commands(3, True), [skip(3)])
        self.assertEqual(gap_commands(256, True), [skip(255), idle()])
        self.assertEqual(gap_commands(257, True), [skip(255), skip(2)])
        self.assertEqual(gap_commands(1, True), [idle()])

    def test_window_lands_each_sample_on_its_target(self):
        rows = [row(0), row(3)]
        commands, covered = window_for(rows, 0, 0, 3, True)
        self.assertEqual(commands, [sample(rows[0]), skip(2), sample(rows[1])])
        self.assertEqual(covered, 2)
        clock = 0
        for command in commands:
            if command['op'] == 'sample':
                self.assertEqual(clock, command['target'])
            clock += ticks_for(command, True)

    def test_legacy_window_splits_across_loads_within_three_slots(self):
        rows = [row(0), row(3)]
        first, covered = window_for(rows, 0, 0, 3, False)
        self.assertEqual((first, covered), ([sample(rows[0])], 1))
        second, covered = window_for(rows, 1, 1, 3, False)
        self.assertEqual(second, [idle(), idle(), sample(rows[1])])
        self.assertEqual(covered, 1)

    def test_window_never_overfills_slots_on_large_gap(self):
        rows = [row(300)]
        commands, covered = window_for(rows, 0, 0, 3, True)
        self.assertLessEqual(len(commands), 3)
        self.assertEqual(covered, 1)
        # skips alone consume 255+45 ticks; the sample lands on tick 300.
        self.assertEqual(commands[-1], sample(rows[0]))

    def test_total_load_cost_for_legacy_and_wide_cards(self):
        rows = [row(0), row(3)]
        self.assertEqual(load_cost(rows, 0, 3, False),
                         {'loads': 2, 'instructions': 4, 'final_clock': 4})
        self.assertEqual(load_cost(rows, 0, 3, True),
                         {'loads': 1, 'instructions': 3, 'final_clock': 4})

    def test_window_resumes_from_the_card_clock_after_a_coast(self):
        rows = [row(3)]
        commands, covered = window_for(rows, 0, 2, 3, True)
        self.assertEqual(commands, [idle(), sample(rows[0])])
        self.assertEqual(covered, 1)


if __name__ == '__main__':
    unittest.main()
