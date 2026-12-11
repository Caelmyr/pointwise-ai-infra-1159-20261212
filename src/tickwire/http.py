"""Local JSON operator API for TickWire."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit

from .console import READS, TOOLS, WRITES
from .ledger.schema import VERSION

MAX_REQUEST = 32768


class Api(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, console):
        self.console = console
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, format, *args):
        pass

    def send_object(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode() + b'\n'
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/healthz':
            self.send_object(200, {'status': 'ok', 'name': 'TickWire', 'schema': VERSION})
        elif path == '/routes':
            routes = sorted(WRITES.keys() | READS.keys() | TOOLS.keys())
            self.send_object(200, {'GET': ['/healthz', '/routes'], 'POST': [f'/v1/{action}' for action in routes]})
        else:
            self.send_object(404, {'error': 'unknown route'})

    def do_POST(self):
        path = urlsplit(self.path).path
        action = path.removeprefix('/v1/')
        if not path.startswith('/v1/') or action not in WRITES.keys() | READS.keys() | TOOLS.keys():
            self.send_object(404, {'error': 'unknown route'})
            return
        try:
            length = int(self.headers.get('Content-Length', '-1'))
            if length < 0 or length > MAX_REQUEST:
                raise ValueError('request body outside size allowance')
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError('incomplete request body')
            result = self.server.console.invoke(action, json.loads(raw))
        except (ValueError, TimeoutError) as error:
            self.send_object(400, {'error': str(error)})
        except OSError:
            self.send_object(503, {'error': 'unable to load work directory'})
        else:
            self.send_object(200, result)
