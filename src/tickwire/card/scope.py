"""Physical card effects scoped by observed clock, load or channel."""
from copy import deepcopy

from ..intake.contracts import name, nonnegative, reject_fields
from ..program.contracts import MAX_CLOCK
from .service import require


def observations(cards, data):
    fields = ('card', 'start', 'end', 'channel', 'after_load', 'count')
    reject_fields(data, fields, ('card',))
    identifier = name(data['card'], 'card')
    card = require(cards, identifier)
    start = nonnegative(data.get('start', 0), 'start', MAX_CLOCK)
    end = nonnegative(data.get('end', MAX_CLOCK), 'end', MAX_CLOCK)
    count = nonnegative(data.get('count', 100), 'count', 200)
    after_load = nonnegative(data.get('after_load', 0), 'after_load', 2 ** 63 - 1)
    channel = nonnegative(data['channel'], 'channel', 31) if 'channel' in data else None
    if not count or end < start:
        raise ValueError('invalid observation window')
    rows = [row for row in card['history'] if row['load'] > after_load and
            start <= row['tick'] < end and (channel is None or channel == row['channel'])]
    return {'card': identifier, 'clock': card['clock'], 'count': len(rows), 'rows': deepcopy(rows[:count])}


def events(cards, data):
    fields = ('card', 'after', 'count', 'op')
    reject_fields(data, fields, ('card',))
    identifier = name(data['card'], 'card')
    card = require(cards, identifier)
    after = nonnegative(data.get('after', 0), 'after', 2 ** 63 - 1)
    count = nonnegative(data.get('count', 50), 'count', 200)
    op = data.get('op')
    if op not in (None, 'coast', 'idle', 'skip', 'sample') or not count:
        raise ValueError('invalid event query')
    matches = [(index, row) for index, row in enumerate(card['events'], 1) if index > after and
               (op is None or row['op'] == op)]
    return {'card': identifier, 'events': [{**deepcopy(row), 'number': index} for index, row in matches[:count]],
            'next_after': matches[count - 1][0] if len(matches) > count else None}


def availability(cards, data):
    reject_fields(data, ('skip', 'unassigned'))
    wanted = data.get('skip')
    unassigned = data.get('unassigned', False)
    if (wanted is not None and type(wanted) is not bool) or type(unassigned) is not bool:
        raise ValueError('availability filters must be boolean')
    return {'cards': [{'card': key, 'clock': card['clock'], 'slots': card['config']['slots']}
                      for key, card in sorted(cards.items())
                      if (wanted is None or wanted == card['config']['skip']) and
                      (not unassigned or card['owner'] is None)]}


def utilization(cards, data):
    fields = ('card', 'start', 'end')
    reject_fields(data, fields, ('card',))
    identifier = name(data['card'], 'card')
    card = require(cards, identifier)
    start = nonnegative(data.get('start', card['config']['clock']), 'start', MAX_CLOCK)
    end = nonnegative(data.get('end', card['clock']), 'end', MAX_CLOCK)
    if not card['config']['clock'] <= start <= end <= card['clock']:
        raise ValueError('utilization range outside observed clock interval')
    buckets = {'sample': 0, 'idle': 0, 'skip': 0, 'coast': 0}
    loads = set()
    for event in card['events']:
        duration = min(end, event['stop']) - max(start, event['start'])
        if duration > 0:
            buckets[event['op']] += duration
            if 'load' in event:
                loads.add(event['load'])
    return {'card': identifier, 'start': start, 'end': end, 'ticks': buckets, 'loads': len(loads)}


def outstanding(cards, data):
    identifier = name(data.get('card'), 'card')
    reject_fields(data, ('card',), ('card',))
    card = require(cards, identifier)
    window = card['window']
    if window is None:
        return {'card': identifier, 'load': None, 'position': None, 'pending': []}
    return {'card': identifier, 'load': window['number'], 'position': window['position'],
            'pending': deepcopy(window['commands'][window['position'] :])}
