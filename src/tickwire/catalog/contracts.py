"""A replay work order is a sealed view of a capture and its absolute ticks."""
from collections import Counter
import hashlib
import json

from ..intake.contracts import name, nonnegative, reject_fields

MAX_PROBES = 72


def assignment(data):
    fields = ('job', 'tape', 'channels', 'first', 'last')
    reject_fields(data, fields, ('job', 'tape'))
    job = name(data['job'], 'job')
    tape = name(data['tape'], 'tape')
    first = nonnegative(data.get('first', 0), 'first', 65535)
    last = nonnegative(data.get('last', 65535), 'last', 65535)
    if last < first:
        raise ValueError('capture interval is inverted')
    channels = data.get('channels')
    if channels is not None:
        if not isinstance(channels, list) or not channels or len(channels) > 32:
            raise ValueError('channels must be a nonempty array of at most 32 values')
        channels = sorted({nonnegative(ch, 'channel', 31) for ch in channels})
    return {'job': job, 'tape': tape, 'first': first, 'last': last, 'channels': channels}


def signed_rows(rows):
    blob = json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(blob).hexdigest()


def profile(rows):
    by_channel = Counter(row['channel'] for row in rows)
    return {'samples': len(rows), 'bytes': sum(len(row['vector']) // 2 for row in rows),
            'channels': {str(key): by_channel[key] for key in sorted(by_channel)},
            'first_tick': rows[0]['tick'], 'last_tick': rows[-1]['tick']}
