"""The probe card's physical instruction vocabulary."""
import hashlib
import json

from ..intake.contracts import nonnegative, reject_fields
from ..wire.contracts import MAX_BODY, parse_hex

MAX_CLOCK = 65536
MAX_SKIP = 255
MAX_SLOTS = 8


def sample(row):
    return {'op': 'sample', 'channel': row['channel'], 'vector': row['vector'], 'target': row['tick']}


def idle():
    return {'op': 'idle'}


def skip(ticks):
    return {'op': 'skip', 'ticks': ticks}


def ticks_for(instruction, supports_skip):
    if not isinstance(instruction, dict):
        raise ValueError('instruction must be an object')
    op = instruction.get('op')
    if op == 'idle':
        reject_fields(instruction, ('op',))
        return 1
    if op == 'sample':
        fields = ('op', 'channel', 'vector', 'target')
        reject_fields(instruction, fields, fields)
        nonnegative(instruction['channel'], 'channel', 31)
        if not parse_hex(instruction['vector'], maximum=MAX_BODY - 9, label='sample'):
            raise ValueError('sample vector is empty')
        nonnegative(instruction['target'], 'target', MAX_CLOCK - 1)
        return 1
    if op == 'skip':
        reject_fields(instruction, ('op', 'ticks'), ('ticks',))
        if not supports_skip:
            raise ValueError('card does not support skip')
        ticks = nonnegative(instruction['ticks'], 'ticks', MAX_SKIP)
        if ticks < 2:
            raise ValueError('skip must consume at least two ticks')
        return ticks
    raise ValueError('unknown instruction')


def fingerprint(instructions):
    normalized = json.dumps(instructions, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(normalized.encode()).hexdigest()


def prepare(instructions, clock, slots, supports_skip):
    if not isinstance(instructions, list) or not 1 <= len(instructions) <= slots:
        raise ValueError('program exceeds available card slots')
    stop = clock
    for command in instructions:
        stop += ticks_for(command, supports_skip)
    if stop > MAX_CLOCK:
        raise ValueError('program exceeds card clock range')
    return {'start': clock, 'stop': stop, 'slots': len(instructions),
            'digest': fingerprint(instructions)}
