import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
ACTIONS = json.loads((ROOT / 'fixtures' / 'actions.json').read_text())


class TestSparseHttp(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.args = [sys.executable, '-m', 'tickwire', '--state', self.directory.name]
        self.env = {**os.environ, 'PYTHONPATH': str(ROOT / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'}
        self.server = subprocess.Popen(self.args + ['serve', '--port', '0'], cwd=ROOT, env=self.env,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.stop)
        port = json.loads(self.server.stdout.readline())['port']
        self.base = f'http://127.0.0.1:{port}'

    def post(self, action, payload):
        request = Request(f'{self.base}/v1/{action}', data=json.dumps(payload).encode(), method='POST')
        with urlopen(request, timeout=5) as response:
            return json.load(response)

    def stop(self):
        self.server.terminate()
        try:
            self.server.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            self.server.kill()
            self.server.communicate(timeout=3)

    def feed_and_order(self):
        for name in ('cut-1', 'cut-2', 'cut-3'):
            self.post('feed', ACTIONS[name])
        self.post('close', {'tape': 'trace'})
        return self.post('order', ACTIONS['assignment'])

    def test_cut_feed_sparse_delivery_and_rejoin_over_http(self):
        sealed = self.feed_and_order()
        self.post('commission', ACTIONS['wide-card'])
        plan = self.post('run-plan', ACTIONS['pair'])
        self.assertEqual(plan['strategy'], 'skip-compressed')
        self.assertEqual(plan['load_cost'], {'loads': 1, 'instructions': 3, 'final_clock': 4})
        self.post('load', ACTIONS['pair'])
        first = self.post('pulse', ACTIONS['pulse-first'])
        self.assertEqual([o['tick'] for o in first['observations']], [0])
        coast = self.post('run-rejoin', {**ACTIONS['pair'], 'clock': 2})
        self.assertEqual(coast['status'], 'waiting')
        self.assertEqual(coast['invalidated_tail'][0], {'op': 'skip', 'ticks': 2})
        # The stored pulse receipt still reads back the original observation.
        self.assertEqual(self.post('pulse', ACTIONS['pulse-first']), first)
        self.post('load', ACTIONS['pair'])
        resumed = self.post('pulse', {**ACTIONS['pair'], 'receipt': 'resume', 'maximum': 3})
        self.assertEqual([(o['tick'], o['target']) for o in resumed['observations']], [(3, 3)])
        reconcile = self.post('run-reconcile', ACTIONS['pair'])
        self.assertEqual(reconcile['mismatches'], 0)
        self.assertEqual(reconcile['digest'], sealed['digest'])

    def test_missed_target_halt_is_reported_over_http(self):
        self.feed_and_order()
        self.post('commission', ACTIONS['wide-card'])
        self.post('load', ACTIONS['pair'])
        self.post('pulse', ACTIONS['pulse-first'])
        report = self.post('run-rejoin', {**ACTIONS['pair'], 'clock': 4})
        self.assertEqual(report['status'], 'halted-missed-target')
        self.assertEqual(report['missed_targets'], [3])
        plan = self.post('run-plan', ACTIONS['pair'])
        self.assertIn('missed target tick 3', plan['refusal'])
        with self.assertRaises(Exception):
            self.post('pulse', {**ACTIONS['pair'], 'receipt': 'late', 'maximum': 3})

    def test_new_routes_are_listed(self):
        with urlopen(self.base + '/routes', timeout=3) as response:
            routes = json.load(response)['POST']
        self.assertIn('/v1/run-plan', routes)
        self.assertIn('/v1/run-rejoin', routes)


if __name__ == '__main__':
    unittest.main()
