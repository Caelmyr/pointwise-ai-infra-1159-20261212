"""Selection and immutable publication of play-ready probe work orders."""
from copy import deepcopy

from ..intake.service import require as require_tape
from ..intake.contracts import name, nonnegative, reject_fields
from .contracts import MAX_PROBES, assignment, profile, signed_rows


def select(capture, rules):
    if not capture['finished']:
        raise ValueError('seal the tape before creating a work order')
    chosen = {}
    for frame in capture['frames']:
        tick = frame['tick']
        if tick < rules['first'] or tick > rules['last']:
            continue
        channels = rules['channels']
        if channels is not None and frame['channel'] not in channels:
            continue
        previous = chosen.get(tick)
        if previous is not None:
            if (frame['channel'], frame['vector']) != (previous['channel'], previous['vector']):
                raise ValueError(f'card can sample only one distinct probe at tick {tick}')
            continue
        chosen[tick] = frame
    if not chosen:
        raise ValueError('work order selection is empty')
    if len(chosen) > MAX_PROBES:
        raise ValueError('work order exceeds probe allowance')
    return [deepcopy(chosen[tick]) for tick in sorted(chosen)]


def publish(orders, tapes, data):
    rules = assignment(data)
    key = rules['job']
    existing = orders.get(key)
    if existing is not None:
        if existing['selector'] != rules:
            raise ValueError('work order is already sealed under another selector')
        return sealed(existing)
    capture = require_tape(tapes, rules['tape'])
    rows = select(capture, rules)
    record = {'selector': rules, 'rows': rows, 'digest': signed_rows(rows), 'profile': profile(rows)}
    orders[key] = record
    return sealed(record)


def require(orders, identifier):
    try:
        return orders[identifier]
    except KeyError as error:
        raise ValueError('unknown work order') from error


def sealed(record):
    return {'job': record['selector']['job'], 'tape': record['selector']['tape'],
            'digest': record['digest'], 'profile': deepcopy(record['profile'])}


def view(orders, data):
    reject_fields(data, ('job', 'index', 'count'), ('job',))
    identifier = name(data['job'], 'job')
    index = nonnegative(data.get('index', 0), 'index', MAX_PROBES)
    count = nonnegative(data.get('count', MAX_PROBES), 'count', MAX_PROBES)
    if not count:
        raise ValueError('count must be positive')
    record = require(orders, identifier)
    rows = record['rows'][index:index + count]
    return {**sealed(record), 'rows': deepcopy(rows),
            'next_index': index + len(rows) if index + len(rows) < len(record['rows']) else None}
