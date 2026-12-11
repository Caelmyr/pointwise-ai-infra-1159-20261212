"""Run bindings and repeatable command receipts."""
from copy import deepcopy

from ..intake.contracts import name, nonnegative, reject_fields
from ..program.contracts import MAX_SLOTS

MAX_RECEIPTS = 4096


def pairing(data, fields=()):
    reject_fields(data, ('job', 'card', *fields), ('job', 'card', *fields))
    return name(data['job'], 'job'), name(data['card'], 'card')


def pulse_request(data):
    job, card = pairing(data, ('receipt', 'maximum'))
    receipt = name(data['receipt'], 'receipt')
    maximum = nonnegative(data['maximum'], 'maximum', MAX_SLOTS)
    if maximum == 0:
        raise ValueError('pulse must allow at least one command')
    return job, card, receipt, maximum


def binding(order, device):
    return {'digest': order['digest'], 'next': 0, 'start': device['clock']}


def replay_receipt(index, key, maximum):
    found = index.get(key)
    if found is None:
        if len(index) >= MAX_RECEIPTS:
            raise ValueError('pulse receipt allowance exceeded')
        return None
    if maximum != found['maximum']:
        raise ValueError('pulse receipt used with a different maximum')
    return deepcopy(found['value'])


def save_receipt(index, key, maximum, value):
    index[key] = {'maximum': maximum, 'value': deepcopy(value)}
    return deepcopy(value)
