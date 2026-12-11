"""Queue sizing and annotated playback projections."""
from .contracts import MAX_SKIP, idle, sample, skip, ticks_for


def contiguous(rows, index, slots):
    """The initial dispatcher sends probes as a compact sequence."""
    return [sample(row) for row in rows[index:index + slots]]


def spacing(gap, supports_skip, slots):
    """Commissioning utility for building an idle interval with a slot budget."""
    if gap < 0:
        raise ValueError('clock is past the requested interval')
    commands = []
    consumed = 0
    while gap and len(commands) < slots:
        if supports_skip and gap > 1:
            advance = min(gap, MAX_SKIP)
            commands.append(skip(advance))
        else:
            advance = 1
            commands.append(idle())
        gap -= advance
        consumed += advance
    return commands, consumed


def project(commands, start, supports_skip):
    projected = []
    clock = start
    for position, command in enumerate(commands):
        stop = clock + ticks_for(command, supports_skip)
        projected.append({'position': position, 'start': clock, 'stop': stop, 'op': command['op'],
                          'target': command.get('target')})
        clock = stop
    return projected


def summary(commands, start, supports_skip):
    projected = project(commands, start, supports_skip)
    samples = [entry for entry in projected if entry['op'] == 'sample']
    return {'start': start, 'stop': projected[-1]['stop'] if projected else start,
            'slots': len(projected), 'samples': len(samples),
            'target_mismatches': [entry for entry in samples if entry['start'] != entry['target']]}
