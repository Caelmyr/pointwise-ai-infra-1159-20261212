"""Capture envelopes and identity rules used by readers and operators."""
import hashlib
import re

from ..wire.contracts import parse_hex

NAME = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,39}\Z')
MAX_CHUNK = 4096
MAX_CUTS = 256
MAX_TAPE = 65536


def name(value, label):
    if not isinstance(value, str) or NAME.fullmatch(value) is None:
        raise ValueError(f'invalid {label}')
    return value


def nonnegative(value, label, upper):
    if type(value) is not int or not 0 <= value <= upper:
        raise ValueError(f'{label} outside [0, {upper}]')
    return value


def reject_fields(data, expected, required=()):
    if not isinstance(data, dict):
        raise ValueError('request must be an object')
    if set(data) - set(expected):
        raise ValueError('unknown request field')
    if set(required) - set(data):
        raise ValueError('required request field missing')


def capture_chunk(data):
    reject_fields(data, ('tape', 'offset', 'hex', 'receipt'), ('tape', 'offset', 'hex', 'receipt'))
    tape = name(data['tape'], 'tape')
    receipt = name(data['receipt'], 'receipt')
    offset = nonnegative(data['offset'], 'offset', MAX_TAPE)
    contents = parse_hex(data['hex'], maximum=MAX_CHUNK, label='capture')
    if not contents:
        raise ValueError('empty capture operation')
    if offset + len(contents) > MAX_TAPE:
        raise ValueError('tape exceeds capture allowance')
    return tape, receipt, offset, contents


def fingerprint(offset, contents):
    digest = hashlib.sha256()
    digest.update(offset.to_bytes(4, 'big'))
    digest.update(contents)
    return digest.hexdigest()


def initial_capture():
    return {'cursor': {'start': 0, 'offset': 0, 'prefix': '', 'overflow': False},
            'frames': [], 'rejected': [], 'receipts': {}, 'finished': False}


def query(data):
    reject_fields(data, ('tape', 'after', 'count', 'channel'), ('tape',))
    tape = name(data['tape'], 'tape')
    after = nonnegative(data.get('after', 0), 'after', MAX_TAPE)
    count = nonnegative(data.get('count', 50), 'count', 200)
    if count == 0:
        raise ValueError('count must be positive')
    channel = data.get('channel')
    if channel is not None:
        channel = nonnegative(channel, 'channel', 31)
    return tape, after, count, channel
