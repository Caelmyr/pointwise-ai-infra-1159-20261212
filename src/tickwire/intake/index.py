"""A combined frame and rejection cursor for export tooling."""
from copy import deepcopy

from .contracts import MAX_TAPE, name, nonnegative, reject_fields


def contents(tapes, data):
    reject_fields(data, ('tape', 'after', 'count', 'kind'), ('tape',))
    tape = name(data['tape'], 'tape')
    if tape not in tapes:
        raise ValueError('tape has not been captured')
    cursor = nonnegative(data.get('after', 0), 'after', MAX_TAPE)
    count = nonnegative(data.get('count', 50), 'count', 200)
    kind = data.get('kind', 'all')
    if kind not in ('all', 'probe', 'issue') or not count:
        raise ValueError('invalid tape export window')
    captured = tapes[tape]
    rows = []
    for label, key in (('probe', 'frames'), ('issue', 'rejected')):
        if kind in ('all', label):
            rows.extend({'kind': label, **item} for item in captured[key] if item['span'][1] > cursor)
    rows.sort(key=lambda item: (item['span'][0], item['span'][1]))
    page = rows[:count]
    return {'tape': tape, 'rows': deepcopy(page),
            'next_after': page[-1]['span'][1] if len(rows) > count else None}


def receipt(tapes, data):
    reject_fields(data, ('tape', 'receipt'), ('tape', 'receipt'))
    tape = name(data['tape'], 'tape')
    key = name(data['receipt'], 'receipt')
    current = tapes.get(tape)
    if current is None or key not in current['receipts']:
        raise ValueError('unknown capture receipt')
    return deepcopy(current['receipts'][key]['result'])


def list_tapes(tapes, data):
    reject_fields(data, ('finished', 'after', 'count'))
    closed = data.get('finished')
    if closed is not None and type(closed) is not bool:
        raise ValueError('finished must be boolean')
    after = name(data['after'], 'after') if 'after' in data else ''
    limit = nonnegative(data.get('count', 50), 'count', 200)
    if limit < 1:
        raise ValueError('count must be positive')
    candidates = [key for key in sorted(tapes) if key > after and (closed is None or closed == tapes[key]['finished'])]
    rows = [{'tape': key, 'finished': tapes[key]['finished'], 'offset': tapes[key]['cursor']['offset']}
            for key in candidates[:limit]]
    return {'rows': rows, 'next_after': candidates[limit - 1] if len(candidates) > limit else None}


def intake_report(tapes, data):
    reject_fields(data, ('tape',), ('tape',))
    tape = name(data['tape'], 'tape')
    try:
        record = tapes[tape]
    except KeyError as error:
        raise ValueError('tape has not been captured') from error
    totals = {}
    for issue in record['rejected']:
        reason = issue['reason']
        totals[reason] = totals.get(reason, 0) + 1
    return {'tape': tape, 'rejected_by_reason': totals, 'receipts': len(record['receipts']),
            'last_frame_end': record['frames'][-1]['span'][1] if record['frames'] else None}
