"""TickWire command line and HTTP server."""
import argparse
import json
from pathlib import Path
import sys

from .console import Console, READS, TOOLS, WRITES


def parser():
    root = argparse.ArgumentParser(prog='tickwire')
    root.add_argument('--state', default='./var/tickwire', help='transactional working directory')
    actions = root.add_subparsers(dest='action', required=True)
    for action in sorted(READS.keys() | WRITES.keys() | TOOLS.keys()):
        command = actions.add_parser(action)
        inputs = command.add_mutually_exclusive_group()
        inputs.add_argument('--json', default='{}', help='inline JSON object')
        inputs.add_argument('--file', type=Path, help='path to JSON input')
    actions.add_parser('demo')
    cmd = actions.add_parser('bench')
    cmd.add_argument('--iterations', type=int, default=10, choices=range(1, 51), metavar='1..50')
    cmd = actions.add_parser('fuzz')
    cmd.add_argument('--iterations', type=int, default=10, choices=range(1, 51), metavar='1..50')
    cmd.add_argument('--seed', type=int, default=11)
    cmd = actions.add_parser('serve')
    cmd.add_argument('--host', default='127.0.0.1')
    cmd.add_argument('--port', type=int, default=23580)
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.action == 'serve':
            from .http import Api

            with Api((args.host, args.port), Console(args.state)) as api:
                print(json.dumps({'port': api.server_port}), flush=True)
                api.serve_forever()
            return 0
        if args.action == 'demo':
            from .diagnostics import demo

            result = demo(Console(args.state))
        elif args.action == 'bench':
            from .diagnostics import bench

            result = bench(args.iterations)
        elif args.action == 'fuzz':
            from .diagnostics import faults

            result = faults(args.seed, args.iterations)
        else:
            data = json.loads(args.file.read_text() if args.file is not None else args.json)
            result = Console(args.state).invoke(args.action, data)
    except (OSError, ValueError, RuntimeError) as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
