"""Read back real delivery against the sealed tape order."""
from copy import deepcopy

from .contracts import pairing
from .controller import get_run, siblings
from ..intake.contracts import name, reject_fields


def mismatch(row, observed):
    problems = []
    if row['tick'] != observed['tick']:
        problems.append('clock')
    if row['channel'] != observed['channel']:
        problems.append('channel')
    if row['vector'] != observed['vector']:
        problems.append('vector')
    return problems


def compare(obj, data):
    job, card = pairing(data)
    record, device = siblings(obj, job, card)
    run = get_run(obj, job, card, record, device)
    results = []
    history = [row for row in device['history'] if row['job'] == job]
    conflicting = 0
    for index, row in enumerate(record['rows']):
        observed = history[index] if index < len(history) else None
        result = {'index': index, 'expected': deepcopy(row), 'observed': deepcopy(observed)}
        if observed is not None:
            differences = mismatch(row, observed)
            result['status'] = 'mismatch' if differences else 'matched'
            result['differences'] = differences
            conflicting += bool(differences)
        else:
            result['status'] = 'awaiting'
        results.append(result)
    return {'job': job, 'card': card, 'digest': run['digest'], 'rows': results,
            'confirmed': run['next'], 'observed': len(history), 'mismatches': conflicting,
            'unplanned': deepcopy(history[len(results):])}


def lookup(obj, data):
    reject_fields(data, ('job', 'card', 'receipt'), ('job', 'card', 'receipt'))
    job = name(data['job'], 'job')
    card = name(data['card'], 'card')
    receipt = name(data['receipt'], 'receipt')
    row = obj['requests'].get(f'{card}/{job}/{receipt}')
    if row is None:
        raise ValueError('unknown pulse receipt')
    return deepcopy(row['value'])


def pending(obj, data):
    job, card = pairing(data)
    record, device = siblings(obj, job, card)
    run = get_run(obj, job, card, record, device)
    rows = record['rows'][run['next']:]
    earliest = rows[0]['tick'] if rows else None
    return {'job': job, 'card': card, 'clock': device['clock'], 'first_unconfirmed': earliest,
            'remaining': len(rows), 'past_first': earliest is not None and device['clock'] > earliest}


def signed_effects(obj, data):
    """Describe receipt coverage without counting the same request twice."""
    job, card = pairing(data)
    record, device = siblings(obj, job, card)
    run = get_run(obj, job, card, record, device)
    receipts = []
    prefix = f'{card}/{job}/'
    for key, entry in obj['requests'].items():
        if key.startswith(prefix):
            value = entry['value']
            receipts.append({'receipt': value['receipt'], 'clock': value['clock'],
                             'confirmed': value['confirmed'], 'samples': len(value['observations'])})
    receipts.sort(key=lambda row: (row['clock'], row['receipt']))
    return {'job': job, 'card': card, 'digest': run['digest'], 'receipts': receipts,
            'effect_count': len(device['history']),
            'signed_count': sum(row['samples'] for row in receipts)}


def delivery_range(obj, data):
    job, card = pairing(data)
    record, device = siblings(obj, job, card)
    run = get_run(obj, job, card, record, device)
    expected = record['rows']
    actual = device['history']
    prefix = 0
    for row, observation in zip(expected, actual):
        if mismatch(row, observation):
            break
        prefix += 1
    return {'job': job, 'card': card, 'matching_prefix': prefix, 'acknowledged': run['next'],
            'first_unmatched': expected[prefix]['tick'] if prefix < len(expected) else None}
