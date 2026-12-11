"""Capture coverage viewed alongside a sealed work order."""
from ..intake.service import require as require_tape
from ..intake.contracts import name, nonnegative, reject_fields
from .service import require


def coverage(orders, tapes, data):
    reject_fields(data, ('job',), ('job',))
    identifier = name(data['job'], 'job')
    order = require(orders, identifier)
    tape = require_tape(tapes, order['selector']['tape'])
    selected = {tuple(row['span']) for row in order['rows']}
    misses = []
    repetitions = []
    for row in tape['frames']:
        if tuple(row['span']) in selected:
            continue
        fields = order['selector']
        in_interval = fields['first'] <= row['tick'] <= fields['last']
        selected_channel = fields['channels'] is None or row['channel'] in fields['channels']
        if in_interval and selected_channel:
            repetitions.append(row['span'][:])
        else:
            misses.append(row['span'][:])
    return {'job': identifier, 'digest': order['digest'], 'selected': len(selected),
            'repeated': repetitions, 'filtered': misses, 'rejected': len(tape['rejected'])}


def vacancies(rows, start, end):
    """Return half-open tick intervals where no probe is assigned."""
    clock = start
    result = []
    for row in rows:
        tick = row['tick']
        if tick < start:
            continue
        if tick >= end:
            break
        if tick > clock:
            result.append([clock, tick])
        clock = tick + 1
    if clock < end:
        result.append([clock, end])
    return result


def gaps(orders, data):
    reject_fields(data, ('job', 'start', 'stop'), ('job',))
    identifier = name(data['job'], 'job')
    order = require(orders, identifier)
    first = nonnegative(data.get('start', order['profile']['first_tick']), 'start', 65536)
    stop = nonnegative(data.get('stop', order['profile']['last_tick'] + 1), 'stop', 65536)
    if stop < first:
        raise ValueError('negative preview interval')
    intervals = vacancies(order['rows'], first, stop)
    return {'job': identifier, 'start': first, 'stop': stop, 'intervals': intervals,
            'vacant_ticks': sum(end - start for start, end in intervals)}


def listing(orders, data):
    reject_fields(data, ('tape', 'after', 'count'))
    tape = name(data['tape'], 'tape') if 'tape' in data else None
    after = name(data['after'], 'after') if 'after' in data else ''
    count = nonnegative(data.get('count', 50), 'count', 200)
    if count == 0:
        raise ValueError('count must be positive')
    keys = [key for key in sorted(orders) if key > after and
            (tape is None or tape == orders[key]['selector']['tape'])]
    return {'jobs': keys[:count], 'next_after': keys[count - 1] if len(keys) > count else None}


def order_channels(orders, data):
    reject_fields(data, ('job',), ('job',))
    identifier = name(data['job'], 'job')
    order = require(orders, identifier)
    channels = {}
    for row in order['rows']:
        key = str(row['channel'])
        if key not in channels:
            channels[key] = {'first': row['tick'], 'last': row['tick'], 'samples': 0, 'octets': 0}
        view = channels[key]
        view['last'] = row['tick']
        view['samples'] += 1
        view['octets'] += len(row['vector']) // 2
    return {'job': identifier, 'channels': channels}


def locate_span(orders, data):
    reject_fields(data, ('job', 'offset'), ('job', 'offset'))
    identifier = name(data['job'], 'job')
    offset = nonnegative(data['offset'], 'offset', 65536)
    order = require(orders, identifier)
    for row in order['rows']:
        start, stop = row['span']
        if start <= offset < stop:
            return {'job': identifier, 'offset': offset, 'span': [start, stop], 'tick': row['tick']}
    return {'job': identifier, 'offset': offset, 'span': None, 'tick': None}
