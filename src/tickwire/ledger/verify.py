"""Verify a work directory before handing it to another operator."""
from ..intake.contracts import reject_fields


def tape_problems(name, tape):
    issues = []
    cursor = tape['cursor']
    left, right = cursor['start'], cursor['offset']
    if left > right or left < 0:
        issues.append(f'{name}: tape cursor range')
    rows = sorted(tape['frames'] + tape['rejected'], key=lambda row: row['span'][0])
    end = 0
    for row in rows:
        first, last = row['span']
        if first < end or last > right or first >= last:
            issues.append(f'{name}: overlapping or out-of-range capture span')
            break
        end = last
    if any(row['result']['offset'] > right for row in tape['receipts'].values()):
        issues.append(f'{name}: capture receipt past tape end')
    return issues


def card_problems(name, card, run):
    issues = []
    current = card['config']['clock']
    seen = 0
    for event in card['events']:
        if event['start'] != current or event['stop'] <= event['start']:
            issues.append(f'{name}: nonmonotone card timeline')
            break
        current = event['stop']
        if event['op'] == 'sample':
            seen += 1
    if current != card['clock']:
        issues.append(f'{name}: card clock differs from event tail')
    if seen != len(card['history']) or (run is not None and seen != run['next']):
        issues.append(f'{name}: observation count differs from card history')
    return issues


def run_problems(name, run, state):
    order = state['orders'].get(run['job'])
    if order is None or run['digest'] != order['digest']:
        return [f'{name}: replay has no matching sealed order']
    if name not in state['cards'] or not 0 <= run['next'] <= len(order['rows']):
        return [f'{name}: replay cursor or card invalid']
    return []


def verify(obj, data):
    reject_fields(data, ())
    issues = []
    for name, tape in sorted(obj['tapes'].items()):
        issues.extend(tape_problems(name, tape))
    for name, card in sorted(obj['cards'].items()):
        issues.extend(card_problems(name, card, obj['runs'].get(name)))
    for name, run in sorted(obj['runs'].items()):
        issues.extend(run_problems(name, run, obj))
    return {'status': 'inconsistent' if issues else 'ok', 'revision': obj['revision'], 'issues': issues,
            'tapes': len(obj['tapes']), 'cards': len(obj['cards']), 'runs': len(obj['runs'])}


def inventory(obj, data):
    reject_fields(data, ())
    captured = sum(len(tape['frames']) for tape in obj['tapes'].values())
    observed = sum(len(card['history']) for card in obj['cards'].values())
    queued = 0
    for card in obj['cards'].values():
        window = card['window']
        if window is not None:
            queued += len(window['commands']) - window['position']
    return {'revision': obj['revision'], 'captured_packets': captured, 'observations': observed,
            'queued_instructions': queued, 'sealed_orders': len(obj['orders']),
            'pulse_receipts': len(obj['requests'])}
