"""A simulated accelerator card reports its own clock and actual effects."""
from ..intake.contracts import name, nonnegative, reject_fields
from ..program.contracts import MAX_CLOCK, MAX_SLOTS


def commission(data):
    reject_fields(data, ('card', 'clock', 'slots', 'skip'), ('card',))
    card = name(data['card'], 'card')
    clock = nonnegative(data.get('clock', 0), 'clock', MAX_CLOCK)
    slots = nonnegative(data.get('slots', 3), 'slots', MAX_SLOTS)
    if not slots:
        raise ValueError('card needs at least one instruction slot')
    wide = data.get('skip', False)
    if type(wide) is not bool:
        raise ValueError('skip capability must be boolean')
    return card, {'clock': clock, 'slots': slots, 'skip': wide}


def card_input(data):
    reject_fields(data, ('card',), ('card',))
    return name(data['card'], 'card')


def clock_report(data):
    reject_fields(data, ('card', 'clock'), ('card', 'clock'))
    return name(data['card'], 'card'), nonnegative(data['clock'], 'clock', MAX_CLOCK)


def fresh(config):
    return {'config': config, 'clock': config['clock'], 'window': None, 'loads': 0,
            'history': [], 'events': [], 'owner': None}


def status(identifier, card):
    window = card['window']
    return {'card': identifier, 'clock': card['clock'], 'slots': card['config']['slots'],
            'skip': card['config']['skip'], 'owner': card['owner'], 'loads': card['loads'],
            'observations': len(card['history']), 'pending': 0 if window is None else
            len(window['commands']) - window['position']}
