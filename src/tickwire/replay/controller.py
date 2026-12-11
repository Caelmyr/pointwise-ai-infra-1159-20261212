"""Work-order control on top of the actual card driver."""
from ..card import service as hardware
from ..catalog import service as orders
from ..program.service import contiguous, summary
from .contracts import binding, pairing, pulse_request, replay_receipt, save_receipt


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


def state(obj, job, card, record, device):
    run = get_run(obj, job, card, record, device)
    index = run['next']
    return {'job': job, 'card': card, 'clock': device['clock'], 'confirmed': index,
            'total': len(record['rows']), 'loads': device['loads'], 'digest': run['digest'],
            'status': 'done' if index == len(record['rows']) else
            ('loaded' if device['window'] is not None else 'waiting')}


def inspect(obj, data):
    job, card = pairing(data)
    record, device = siblings(obj, job, card)
    return state(obj, job, card, record, device)


def dispatch(obj, data):
    job, card = pairing(data)
    record, device = siblings(obj, job, card)
    run = get_run(obj, job, card, record, device)
    if run['next'] == len(record['rows']):
        return state(obj, job, card, record, device)
    if device['window'] is not None:
        return state(obj, job, card, record, device)
    commands = contiguous(record['rows'], run['next'], device['config']['slots'])
    layout = summary(commands, device['clock'], device['config']['skip'])
    load = hardware.load(device, job, commands)
    obj['runs'][card] = {**run, 'job': job}
    return {**state(obj, job, card, record, device), 'window': load, 'projection': layout}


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
    events = hardware.pulse(device, maximum)
    observations = [event['observation'] for event in events if event['op'] == 'sample']
    run['next'] += len(observations)
    result = {**state(obj, job, card, record, device), 'receipt': receipt,
              'observations': observations, 'events': events}
    return save_receipt(obj['requests'], key, maximum, result)
