from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tickwire.ledger.schema import MAX_TRAIL, append, empty
from tickwire.ledger.store import Store, trail
from tickwire.ledger.verify import card_problems, inventory, verify


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = Store(self.directory.name)

    def test_rejected_mutation_does_not_commit_partial_state(self):
        def broken(obj):
            obj['requests']['unfinished'] = {}
            raise ValueError('withhold')

        with self.assertRaisesRegex(ValueError, 'withhold'):
            self.store.mutate('pulse', 'a', broken)
        self.assertEqual(self.store.inspect(inventory_empty)['pulse_receipts'], 0)
        self.assertFalse(self.store.path.exists())

    def test_second_instance_reads_committed_revisions(self):
        self.store.mutate('feed', 'r0', lambda obj: obj['requests'].update(first={'receipt': 'a'}))
        reopened = Store(self.directory.name)
        self.assertEqual(reopened.inspect(lambda obj: obj['requests']['first']), {'receipt': 'a'})
        self.assertEqual(reopened.inspect(lambda obj: trail(obj, 0, 1))['events'][0]['revision'], 1)
        self.assertFalse(list(Path(self.directory.name).glob('.console-*')))

    def test_parallel_writers_each_preserve_their_effect(self):
        def change(index):
            store = Store(self.directory.name)
            key = str(index)
            store.mutate('load', key, lambda obj: obj['requests'].update({key: {}}))

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(change, range(10)))
        obj = self.store.inspect(lambda record: record)
        self.assertEqual(set(obj['requests']), {str(i) for i in range(10)})
        self.assertEqual([row['revision'] for row in obj['trail']], list(range(1, 11)))

    def test_repeat_noop_does_not_advance_revision(self):
        self.assertIsNone(self.store.mutate('load', 'r', lambda obj: None))
        self.assertEqual(self.store.inspect(inventory_empty)['revision'], 0)

    def test_trail_pages_cap_and_preserve_real_sequence(self):
        obj = empty()
        for _ in range(MAX_TRAIL + 5):
            append(obj, 'pulse', 'card')
        first = trail(obj, 0, 2)
        following = trail(obj, first['next_after'], 3)
        self.assertEqual(first['oldest'], 6)
        self.assertEqual([row['revision'] for row in following['events']], [8, 9, 10])

    def test_schema_rejects_unsupported_revision_and_verifies_clean_state(self):
        self.assertEqual(self.store.inspect(lambda obj: verify(obj, {}))['status'], 'ok')
        self.store.path.write_text('{"version":2}')
        with self.assertRaisesRegex(ValueError, 'unrecognized'):
            self.store.inspect(inventory_empty)

    def test_clock_trail_gap_is_detected(self):
        card = {'config': {'clock': 0}, 'clock': 3, 'events': [{'op': 'idle', 'start': 2, 'stop': 3}], 'history': []}
        self.assertIn('r: nonmonotone card timeline', card_problems('r', card, None))


def inventory_empty(obj):
    return inventory(obj, {})
