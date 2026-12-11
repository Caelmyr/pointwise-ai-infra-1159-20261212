"""Manage tape offsets, serializable receipts and paginated inspection."""
from copy import deepcopy

from ..wire.service import end_of_tape, scan
from .contracts import MAX_CUTS, capture_chunk, fingerprint, initial_capture, name, query, reject_fields


def accept(tapes, data):
    tape, receipt, offset, contents = capture_chunk(data)
    current = tapes.get(tape, initial_capture())
    signature = fingerprint(offset, contents)
    prior = current['receipts'].get(receipt)
    if prior is not None:
        if prior['signature'] != signature:
            raise ValueError('capture receipt already used for other bytes')
        return deepcopy(prior['result'])
    if current['finished']:
        raise ValueError('tape is closed')
    if current['cursor']['offset'] != offset:
        raise ValueError('input offset differs from capture tail')
    if len(current['receipts']) >= MAX_CUTS:
        raise ValueError('tape fragment allowance exceeded')
    cursor, frames, rejected = scan(current['cursor'], contents)
    result = {'tape': tape, 'receipt': receipt, 'offset': cursor['offset'],
              'accepted': len(frames), 'rejected': len(rejected),
              'open_packet': cursor['offset'] > cursor['start']}
    current['cursor'] = cursor
    current['frames'].extend(frames)
    current['rejected'].extend(rejected)
    current['receipts'][receipt] = {'signature': signature, 'result': result}
    tapes[tape] = current
    return deepcopy(result)


def close(tapes, data):
    reject_fields(data, ('tape',), ('tape',))
    tape = name(data['tape'], 'tape')
    current = require(tapes, tape)
    if not current['finished']:
        current['rejected'].extend(end_of_tape(current['cursor']))
        current['finished'] = True
    return summary(tape, current)


def require(tapes, tape):
    try:
        return tapes[tape]
    except KeyError as error:
        raise ValueError('tape has not been captured') from error


def summary(tape, current):
    return {'tape': tape, 'offset': current['cursor']['offset'], 'finished': current['finished'],
            'accepted': len(current['frames']), 'rejected': len(current['rejected'])}


def inspect(tapes, data):
    tape, after, count, channel = query(data)
    current = require(tapes, tape)
    candidates = [frame for frame in current['frames']
                  if frame['span'][1] > after and (channel is None or channel == frame['channel'])]
    frames = candidates[:count]
    rejects = [issue for issue in current['rejected'] if issue['span'][1] > after][:count]
    return {**summary(tape, current), 'frames': deepcopy(frames), 'issues': deepcopy(rejects),
            'next_after': frames[-1]['span'][1] if len(candidates) > count else None}


def tail(tapes, data):
    reject_fields(data, ('tape',), ('tape',))
    tape = name(data['tape'], 'tape')
    current = require(tapes, tape)
    return {**summary(tape, current), 'open_packet': (not current['finished'] and
            current['cursor']['offset'] > current['cursor']['start'])}
