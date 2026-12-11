import unittest

from tickwire.catalog import coverage, service as orders
from tickwire.catalog.contracts import assignment


class TestCatalog(unittest.TestCase):
    def setUp(self):
        self.row = {'tick': 5, 'channel': 2, 'vector': '0044', 'span': [0, 9]}
        self.earlier = {'tick': 1, 'channel': 3, 'vector': 'aa', 'span': [9, 17]}
        self.repeated = {**self.row, 'span': [17, 26]}
        self.tapes = {'edge': {'finished': True, 'frames': [self.row, self.earlier, self.repeated], 'rejected': []}}
        self.orders = {}
        self.spec = {'job': 'collect', 'tape': 'edge'}

    def test_order_uses_absolute_tick_order_not_capture_order(self):
        orders.publish(self.orders, self.tapes, self.spec)
        view = orders.view(self.orders, {'job': 'collect'})
        self.assertEqual(view['rows'], [self.earlier, self.row])
        self.assertEqual(view['profile']['bytes'], 3)
        self.assertEqual(view['profile']['first_tick'], 1)

    def test_sealed_selector_is_idempotent(self):
        first = orders.publish(self.orders, self.tapes, {**self.spec, 'channels': [3, 2]})
        duplicate = orders.publish(self.orders, self.tapes, {**self.spec, 'channels': [2, 3, 3]})
        self.assertEqual(first, duplicate)
        with self.assertRaisesRegex(ValueError, 'another selector'):
            orders.publish(self.orders, self.tapes, {**self.spec, 'channels': [2]})

    def test_distinct_probes_same_device_tick_conflict(self):
        self.tapes['edge']['frames'].append({**self.row, 'channel': 4, 'span': [26, 36]})
        with self.assertRaisesRegex(ValueError, 'tick 5'):
            orders.publish(self.orders, self.tapes, self.spec)
        self.assertEqual(self.orders, {})

    def test_filter_and_report_repeated_spans(self):
        sealed = orders.publish(self.orders, self.tapes, {**self.spec, 'first': 2, 'last': 7})
        info = coverage.coverage(self.orders, self.tapes, {'job': 'collect'})
        self.assertEqual(info['digest'], sealed['digest'])
        self.assertEqual(info['filtered'], [[9, 17]])
        self.assertEqual(info['repeated'], [[17, 26]])
        counts = coverage.order_channels(self.orders, {'job': 'collect'})
        self.assertEqual(counts['channels']['2']['octets'], 2)

    def test_gap_preview_respects_half_open_boundary(self):
        orders.publish(self.orders, self.tapes, self.spec)
        gaps = coverage.gaps(self.orders, {'job': 'collect', 'start': 0, 'stop': 5})
        self.assertEqual(gaps['intervals'], [[0, 1], [2, 5]])
        self.assertEqual(gaps['vacant_ticks'], 4)

    def test_unfinished_or_impossible_range_rejected(self):
        self.tapes['edge']['finished'] = False
        with self.assertRaisesRegex(ValueError, 'seal'):
            orders.publish(self.orders, self.tapes, self.spec)
        with self.assertRaisesRegex(ValueError, 'inverted'):
            assignment({**self.spec, 'first': 9, 'last': 3})
        with self.assertRaises(ValueError):
            assignment({**self.spec, 'channels': [False]})
