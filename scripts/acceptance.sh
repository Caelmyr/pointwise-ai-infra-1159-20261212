#!/usr/bin/env bash
# Reproducible TickWire acceptance run for the sparse cut-feed work order.
#
# It feeds fixtures/actions.json cut-1..cut-3 in three separate CLI processes
# (simulating a collector restart mid-tape), compares the sealed order against
# the whole-tape fixtures/sparse-feed.json, then replays the order on both a
# legacy card and a skip-capable card, including the reconnect/coast and the
# missed-target halt.
#
# Usage:  bash scripts/acceptance.sh
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
export PYTHONPATH="$ROOT/src" PYTHONDONTWRITEBYTECODE=1
PY=python3

WORK=$(mktemp -d)
WHOLE=$(mktemp -d)
REQ=$(mktemp -d)
trap 'rm -rf "$WORK" "$WHOLE" "$REQ"' EXIT

$PY -I - "$REQ" <<'PYEOF'
import json, sys
target = sys.argv[1]
actions = json.load(open('fixtures/actions.json'))
for key, payload in actions.items():
    with open(f'{target}/{key}.json', 'w') as handle:
        json.dump(payload, handle)
PYEOF

tw() { $PY -m tickwire --state "$WORK" "$@"; }
say() { printf '\n=== %s ===\n' "$1"; }

say '1. cut feed across three processes, then seal'
tw feed --file "$REQ/cut-1.json"
tw feed --file "$REQ/cut-2.json"
tw feed --file "$REQ/cut-3.json"
tw close --json '{"tape":"trace"}'

say '2. whole-tape reference order'
$PY -m tickwire --state "$WHOLE" feed --file fixtures/sparse-feed.json
$PY -m tickwire --state "$WHOLE" close --json '{"tape":"trace"}' >/dev/null
CUT_DIGEST=$(tw order --file "$REQ/assignment.json" | $PY -c 'import json,sys; print(json.load(sys.stdin)["digest"])')
ALL_DIGEST=$($PY -m tickwire --state "$WHOLE" order --file "$REQ/assignment.json" \
  | $PY -c 'import json,sys; print(json.load(sys.stdin)["digest"])')
test "$CUT_DIGEST" = "$ALL_DIGEST" && echo "digests match: $CUT_DIGEST"
tw order-view --json '{"job":"display"}'

say '3. legacy card (slots=3, skip=false): two loads, four instructions'
tw commission --file "$REQ/legacy-card.json"
tw run-plan --file "$REQ/pair.json"
tw load --file "$REQ/pair.json" >/dev/null
tw pulse --file "$REQ/pulse-first.json"
tw load --file "$REQ/pair.json" >/dev/null
tw pulse --json '{"card":"card-a","job":"display","maximum":3,"receipt":"legacy-second"}'
tw run-reconcile --file "$REQ/pair.json"

say '4. skip-capable card on a fresh state: one compressed load'
WIDE=$(mktemp -d); trap 'rm -rf "$WORK" "$WHOLE" "$REQ" "$WIDE"' EXIT
for n in cut-1 cut-2 cut-3; do $PY -m tickwire --state "$WIDE" feed --file "$REQ/$n.json" >/dev/null; done
$PY -m tickwire --state "$WIDE" close --json '{"tape":"trace"}' >/dev/null
$PY -m tickwire --state "$WIDE" order --file "$REQ/assignment.json" >/dev/null
$PY -m tickwire --state "$WIDE" commission --file "$REQ/wide-card.json"
$PY -m tickwire --state "$WIDE" run-plan --file "$REQ/pair.json"
$PY -m tickwire --state "$WIDE" load --file "$REQ/pair.json" >/dev/null
$PY -m tickwire --state "$WIDE" pulse --file "$REQ/pulse-next.json"
$PY -m tickwire --state "$WIDE" run-reconcile --file "$REQ/pair.json"

say '5. reconnect: pulse-first, coast to clock 2, resume; second sample stays at tick 3'
$PY -m tickwire --state "$WIDE" run-view --file "$REQ/pair.json"
COAST=$(mktemp -d); trap 'rm -rf "$WORK" "$WHOLE" "$REQ" "$WIDE" "$COAST"' EXIT
for n in cut-1 cut-2 cut-3; do $PY -m tickwire --state "$COAST" feed --file "$REQ/$n.json" >/dev/null; done
$PY -m tickwire --state "$COAST" close --json '{"tape":"trace"}' >/dev/null
$PY -m tickwire --state "$COAST" order --file "$REQ/assignment.json" >/dev/null
$PY -m tickwire --state "$COAST" commission --file "$REQ/wide-card.json" >/dev/null
$PY -m tickwire --state "$COAST" load --file "$REQ/pair.json" >/dev/null
$PY -m tickwire --state "$COAST" pulse --file "$REQ/pulse-first.json"
$PY -m tickwire --state "$COAST" run-rejoin --json '{"card":"card-a","job":"display","clock":2}'
$PY -m tickwire --state "$COAST" pulse --file "$REQ/pulse-first.json"   # receipt replay, no re-trigger
$PY -m tickwire --state "$COAST" load --file "$REQ/pair.json" >/dev/null
$PY -m tickwire --state "$COAST" pulse --json '{"card":"card-a","job":"display","maximum":3,"receipt":"resume"}'
$PY -m tickwire --state "$COAST" run-reconcile --file "$REQ/pair.json"

say '6. missed target: rejoin clock 4 halts the run and blocks later samples'
LATE=$(mktemp -d); trap 'rm -rf "$WORK" "$WHOLE" "$REQ" "$WIDE" "$COAST" "$LATE"' EXIT
for n in cut-1 cut-2 cut-3; do $PY -m tickwire --state "$LATE" feed --file "$REQ/$n.json" >/dev/null; done
$PY -m tickwire --state "$LATE" close --json '{"tape":"trace"}' >/dev/null
$PY -m tickwire --state "$LATE" order --file "$REQ/assignment.json" >/dev/null
$PY -m tickwire --state "$LATE" commission --file "$REQ/wide-card.json" >/dev/null
$PY -m tickwire --state "$LATE" load --file "$REQ/pair.json" >/dev/null
$PY -m tickwire --state "$LATE" pulse --file "$REQ/pulse-first.json" >/dev/null
$PY -m tickwire --state "$LATE" run-rejoin --json '{"card":"card-a","job":"display","clock":4}'
$PY -m tickwire --state "$LATE" run-plan --file "$REQ/pair.json"
set +e
$PY -m tickwire --state "$LATE" load --file "$REQ/pair.json"
test $? -eq 2 || { echo 'expected load refusal'; exit 1; }
set -e

say '7. regression suite'
$PY -m unittest discover -s tests -p 'test_*.py'
echo
echo 'ACCEPTANCE OK'
