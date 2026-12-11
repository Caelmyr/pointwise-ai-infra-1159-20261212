import unittest

from tickwire.program import commissioning, contracts as instructions, service as windows


class TestProgram(unittest.TestCase):
    def setUp(self):
        self.probe = instructions.sample({'channel': 5, 'tick': 3, 'vector': '0008'})

    def test_legacy_card_refuses_skip_before_any_runtime_effect(self):
        with self.assertRaisesRegex(ValueError, 'does not support'):
            instructions.prepare([instructions.skip(2)], 0, 3, False)
        with self.assertRaisesRegex(ValueError, 'available card slots'):
            instructions.prepare([instructions.idle()] * 4, 0, 3, False)

    def test_device_slot_counts_do_not_measure_elapsed_ticks(self):
        commands = [instructions.skip(3), self.probe]
        report = commissioning.sample_fences({'commands': commands, 'slots': 3, 'skip': True})
        self.assertEqual(report['end'], 4)
        self.assertEqual(report['empty_ticks'], 3)
        self.assertEqual(report['free_slots'], 1)
        self.assertEqual(report['samples'], [{'at': 3, 'target': 3, 'delta': 0}])

    def test_legacy_preview_stops_when_its_slots_are_full(self):
        result = commissioning.interval({'clock': 2, 'end': 8, 'skip': False, 'slots': 2})
        self.assertEqual(result['commands'], [{'op': 'idle'}] * 2)
        self.assertEqual(result['stop'], 4)
        self.assertFalse(result['complete'])

    def test_partial_gap_lands_on_a_residual_single_tick(self):
        commands, used = windows.spacing(256, True, 2)
        self.assertEqual(commands, [{'op': 'skip', 'ticks': 255}, {'op': 'idle'}])
        self.assertEqual(used, 256)
        self.assertEqual(commissioning.reachability({'clock': 65535})['maximum_end'], 65536)

    def test_boundary_inside_skip_distinct_from_instruction_boundary(self):
        request = {'commands': [instructions.skip(3), self.probe], 'skip': True}
        inside = commissioning.locate({**request, 'boundary': 2})
        exactly = commissioning.locate({**request, 'boundary': 3})
        self.assertEqual((inside['inside'], inside['position']), (True, 0))
        self.assertEqual((exactly['inside'], exactly['position']), (False, 1))

    def test_rejects_clock_overflow_or_invalid_instruction(self):
        with self.assertRaisesRegex(ValueError, 'clock range'):
            instructions.prepare([instructions.idle()], 65536, 1, False)
        with self.assertRaisesRegex(ValueError, 'at least two'):
            instructions.ticks_for({'op': 'skip', 'ticks': 1}, True)
        with self.assertRaises(ValueError):
            instructions.ticks_for({**self.probe, 'vector': 'gg'}, False)
