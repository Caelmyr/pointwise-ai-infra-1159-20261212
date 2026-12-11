"""Work-order control on top of the actual card driver."""
from copy import deepcopy

from ..card import service as hardware
from ..catalog import service as orders
from ..intake.contracts import nonnegative
from ..program.contracts import MAX_CLOCK
from .contracts import binding, pairing, pulse_request, replay_receipt, save_receipt
from .planning import (describe, load_cost, project_window, strategy_name,
                       unreachable_reason, window_for)


def rejoin_input(data):
    job, card = pairing(data, ('clock',))
    clock = nonnegative(data['clock'], 'clock', MAX_CLOCK)
    return job, card, clock


def siblings(obj, job, card):
    record = orders.require(obj['orders'], job)
    device = hardware.require(obj['cards'], card)
    return record, device


def get_run(obj, job, card, record, device):
    run = obj['runs'].get(card)
    if run is None:
        return binding(record, device)
    if run['job'] != job or run['digest'] != record['digest']:
        raise ValueError('card belongs to a different sealed work order')
    return run


def missed_targets(run, record, clock):
    """Unconfirmed samples whose original target tick is already behind us."""
    return [row['tick'] for row in record['rows'][run['next']:] if row['tick'] < clock]


def state(obj, job, card, record, device, run=None):
    run = run or get_run(obj, job, card, record, device)
    index = run['next']
    missed = missed_targets(run, record, device['clock'])
    status = 'done' if index == len(record['rows']) else (
        'halted-missed-target' if missed else (
            'loaded' if device['window'] is not None else 'waiting'))
    return {'job': job, 'card': card, 'clock': device['clock'], 'confirmed': index,
            'total': len(record['rows']), 'loads': device['loads'], 'digest': run['digest'],
            'strategy': strategy_name(device['config']['skip']),
            'status': status,
            'waiting_targets': [row['tick'] for row in record['rows'][index:]],
            'missed_targets': missed}


def inspect(obj, data):
    job, card = pairing(data)
    record, device = siblings(obj, job, card)
    return state(obj, job, card, record, device)


def plan_view(obj, data):
    """Preview the next window and the total load cost without touching the card."""
    job, card = pairing(data)
    record, device = siblings(obj, job, card)
    run = get_run(obj, job, card, record, device)
    supports_skip = device['config']['skip']
    slots = device['config']['slots']
    rows = record['rows'][run['next']:]
    payload = {**state(obj, job, card, record, device, run),
               **describe(supports_skip), 'slots': slots}
    missed = missed_targets(run, record, device['clock'])
    if missed:
        return {**payload, 'window': None, 'load_cost': None,
                'refusal': f'missed target tick {missed[0]}; no further samples will be sent'}
    if not rows:
        return {**payload, 'window': {'commands': [], 'projection': []},
                'load_cost': {'loads': 0, 'instructions': 0, 'final_clock': device['clock']}}
    commands, covered = window_for(rows, 0, device['clock'], slots, supports_skip)
    try:
        cost = load_cost(rows, device['clock'], slots, supports_skip)
    except ValueError as error:
        cost = None
        refusal = str(error)
    else:
        refusal = None
    return {**payload,
            'window': {'commands': commands, 'covered': covered,
                       'projection': project_window(commands, device['clock'], supports_skip)},
            'load_cost': cost, 'refusal': refusal}


def dispatch(obj, data):
    job, card = pairing(data)
    record, device = siblings(obj, job, card)
    run = get_run(obj, job, card, record, device)
    if run['next'] == len(record['rows']):
        return state(obj, job, card, record, device, run)
    missed = missed_targets(run, record, device['clock'])
    if missed:
        # The target tick is already behind the real clock: refuse to fire a
        # late sample and never dispatch later samples on this work order.
        raise ValueError(f'missed target tick {missed[0]}; work order halted, '
                         'no further samples will be sent')
    if device['window'] is not None:
        return state(obj, job, card, record, device, run)
    supports_skip = device['config']['skip']
    rows = record['rows'][run['next']:]
    reason = unreachable_reason(rows, 0, device['clock'],
                                device['config']['slots'], supports_skip)
    if reason is not None:
        raise ValueError(reason)
    commands, covered = window_for(rows, 0, device['clock'],
                                   device['config']['slots'], supports_skip)
    layout = hardware.load(device, job, commands)
    obj['runs'][card] = {**run, 'job': job}
    projection = project_window(commands, layout['start'], supports_skip)
    return {**state(obj, job, card, record, device, obj['runs'][card]),
            'window': {**layout, 'covered': covered},
            'projection': projection, **describe(supports_skip)}


def execute(obj, data):
    job, card, receipt, maximum = pulse_request(data)
    key = f'{card}/{job}/{receipt}'
    old = replay_receipt(obj['requests'], key, maximum)
    if old is not None:
        return old
    record, device = siblings(obj, job, card)
    run = get_run(obj, job, card, record, device)
    if card not in obj['runs']:
        raise ValueError('load a window before executing the work order')
    if missed_targets(run, record, device['clock']):
        raise ValueError('work order is halted after a missed target tick')
    events = hardware.pulse(device, maximum)
    observations = [event['observation'] for event in events if event['op'] == 'sample']
    run['next'] += len(observations)
    result = {**state(obj, job, card, record, device, run), 'receipt': receipt,
              'observations': observations, 'events': events}
    return save_receipt(obj['requests'], key, maximum, result)


def reattach(obj, data):
    """Report the device's trusted clock after a disconnect.

    A larger clock means the card coasted while detached: the unexecuted tail
    of the outstanding load is obsolete and the window is dropped.  Already
    confirmed observations and their receipts stay valid; if the coast crossed
    an unconfirmed target the run halts and later samples are never sent.
    """
    job, card, trusted = rejoin_input(data)
    record, device = siblings(obj, job, card)
    run = get_run(obj, job, card, record, device)
    before = device['clock']
    hardware.rejoin(obj['cards'], {'card': card, 'clock': trusted})
    stale = device['window']
    invalidated = []
    if stale is not None and trusted > before:
        invalidated = deepcopy(stale['commands'][stale['position']:])
        device['window'] = None
    missed = missed_targets(run, record, device['clock'])
    return {**state(obj, job, card, record, device, run),
            'invalidated_tail': invalidated,
            'note': ('coast crossed unconfirmed targets; run halted' if missed else
                     'outstanding load tail obsolete; plan and load a fresh window')}
