"""A deterministic card driver with separate load and pulse operations."""
from copy import deepcopy

from ..program.contracts import prepare, ticks_for
from .contracts import card_input, clock_report, commission, fresh, status


def require(cards, identifier):
    try:
        return cards[identifier]
    except KeyError as error:
        raise ValueError('unknown card') from error


def initialize(cards, data):
    identifier, config = commission(data)
    card = cards.get(identifier)
    if card is None:
        card = fresh(config)
        cards[identifier] = card
    elif config != card['config']:
        raise ValueError('card is already commissioned with different capabilities')
    return status(identifier, card)


def load(card, job, commands):
    if card['owner'] not in (None, job):
        raise ValueError('card is assigned to another work order')
    if card['window'] is not None:
        raise ValueError('finish the current window before another load')
    config = card['config']
    layout = prepare(commands, card['clock'], config['slots'], config['skip'])
    card['loads'] += 1
    card['owner'] = job
    card['window'] = {'commands': deepcopy(commands), 'position': 0, 'number': card['loads']}
    return {'load': card['loads'], **layout}


def pulse(card, maximum):
    window = card['window']
    if window is None:
        raise ValueError('card is waiting for a window')
    executed = []
    while window['position'] < len(window['commands']) and len(executed) < maximum:
        position = window['position']
        instruction = window['commands'][position]
        old_clock = card['clock']
        card['clock'] += ticks_for(instruction, card['config']['skip'])
        event = {'op': instruction['op'], 'start': old_clock, 'stop': card['clock'],
                 'load': window['number'], 'position': position}
        if instruction['op'] == 'sample':
            observation = {'job': card['owner'], 'tick': old_clock, 'channel': instruction['channel'],
                           'vector': instruction['vector'], 'target': instruction['target'],
                           'load': window['number']}
            card['history'].append(observation)
            event['observation'] = observation
        window['position'] += 1
        card['events'].append(event)
        executed.append(event)
    if window['position'] == len(window['commands']):
        card['window'] = None
    return deepcopy(executed)


def rejoin(cards, data):
    identifier, clock = clock_report(data)
    card = require(cards, identifier)
    if clock < card['clock']:
        raise ValueError('card reports an earlier clock')
    if clock > card['clock']:
        card['events'].append({'op': 'coast', 'start': card['clock'], 'stop': clock})
        card['clock'] = clock
    # Reattachment retains the outstanding load in the old driver.
    return status(identifier, card)


def show(cards, data):
    identifier = card_input(data)
    card = require(cards, identifier)
    return {**status(identifier, card), 'history': deepcopy(card['history']),
            'events': deepcopy(card['events'])}
