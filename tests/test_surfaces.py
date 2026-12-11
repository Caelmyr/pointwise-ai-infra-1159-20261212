import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tickwire.diagnostics import packet

ROOT = Path(__file__).resolve().parents[1]


class TestSurfaces(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.args = [sys.executable, '-m', 'tickwire', '--state', self.directory.name]
        self.env = {**os.environ, 'PYTHONPATH': str(ROOT / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'}

    def cli(self, action, data=None):
        argv = self.args + [action]
        if data is not None:
            argv.extend(['--json', json.dumps(data)])
        result = subprocess.run(argv, cwd=ROOT, env=self.env, capture_output=True, text=True, check=True, timeout=5)
        return json.loads(result.stdout)

    def test_real_cli_roundtrip_and_restart(self):
        demo = self.cli('demo')
        opts = {'job': 'startup', 'card': 'rack-a', 'receipt': 'delivery', 'maximum': 3}
        after_restart = self.cli('pulse', opts)
        self.assertEqual(after_restart, demo['receipt'])
        self.assertEqual(after_restart['observations'], demo['effects'])

    def test_http_process_uses_same_store_as_cli(self):
        fragment = {'tape': 'wire', 'offset': 0, 'receipt': 'frag1', 'hex': packet().hex()}
        original = self.cli('feed', fragment)
        server = subprocess.Popen(self.args + ['serve', '--port', '0'], cwd=ROOT, env=self.env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, server)
        base = f'http://127.0.0.1:{json.loads(server.stdout.readline())["port"]}'
        with urlopen(base + '/healthz', timeout=3) as response:
            self.assertEqual(json.load(response)['status'], 'ok')
        with urlopen(base + '/routes', timeout=3) as response:
            self.assertIn('/v1/feed', json.load(response)['POST'])
        request = Request(base + '/v1/feed', data=json.dumps(fragment).encode(), method='POST')
        with urlopen(request, timeout=3) as response:
            self.assertEqual(json.load(response), original)
        wrong = Request(base + '/v1/feed', data=b'{}', method='POST')
        with self.assertRaises(HTTPError) as error:
            urlopen(wrong, timeout=3)
        with error.exception as response:
            self.assertEqual(response.code, 400)
            self.assertIn('error', json.load(response))
        tail = Request(base + '/v1/tail', data=b'{"tape":"wire"}', method='POST')
        with urlopen(tail, timeout=3) as response:
            self.assertEqual(json.load(response)['accepted'], 1)

    @staticmethod
    def stop(server):
        server.terminate()
        try:
            server.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            server.kill()
            server.communicate(timeout=3)
