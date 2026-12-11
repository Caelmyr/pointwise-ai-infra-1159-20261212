"""Preview instructions and budget characteristics before touching a card."""
from ..intake.contracts import nonnegative, reject_fields
from .contracts import MAX_CLOCK, MAX_SLOTS, prepare
from .service import project, spacing, summary


def constraints(data):
    clock = nonnegative(data.get('clock', 0), 'clock', MAX_CLOCK)
    slots = nonnegative(data.get('slots', 3), 'slots', MAX_SLOTS)
    wide = data.get('skip', False)
    if slots == 0 or type(wide) is not bool:
        raise ValueError('invalid commissioning capability')
    return clock, slots, wide


def interval(data):
    fields = ('clock', 'slots', 'skip', 'end')
    reject_fields(data, fields, ('end',))
    clock, slots, wide = constraints(data)
    end = nonnegative(data['end'], 'end', MAX_CLOCK)
    if end < clock:
        raise ValueError('idle end before current clock')
    commands, advance = spacing(end - clock, wide, slots)
    return {'commands': commands, 'projection': project(commands, clock, wide),
            'clock': clock, 'stop': clock + advance, 'complete': clock + advance == end}


def evaluate(data):
    fields = ('clock', 'slots', 'skip', 'commands')
    reject_fields(data, fields, ('commands',))
    clock, slots, wide = constraints(data)
    instructions = data['commands']
    validated = prepare(instructions, clock, slots, wide)
    return {**validated, **summary(instructions, clock, wide),
            'projection': project(instructions, clock, wide)}


def crossings(commands, start, limit, wide):
    """Preview the next instruction index at or after a time boundary."""
    if limit < start:
        raise ValueError('boundary before window start')
    rows = project(commands, start, wide)
    for record in rows:
        if record['stop'] > limit:
            return {'boundary': limit, 'position': record['position'],
                    'kind': record['op'], 'inside': record['start'] < limit}
    return {'boundary': limit, 'position': len(rows), 'kind': None, 'inside': False}


def locate(data):
    fields = ('clock', 'slots', 'skip', 'commands', 'boundary')
    reject_fields(data, fields, ('commands', 'boundary'))
    clock, slots, wide = constraints(data)
    commands = data['commands']
    prepare(commands, clock, slots, wide)
    boundary = nonnegative(data['boundary'], 'boundary', MAX_CLOCK)
    return crossings(commands, clock, boundary, wide)


def sample_fences(data):
    """Summarize the actual effect dates and intervals of a proposed load."""
    fields = ('clock', 'slots', 'skip', 'commands')
    reject_fields(data, fields, ('commands',))
    clock, slots, wide = constraints(data)
    commands = data['commands']
    budget = prepare(commands, clock, slots, wide)
    projections = project(commands, clock, wide)
    samples, empty_ticks = [], 0
    lag = 0
    for command in projections:
        if command['op'] != 'sample':
            empty_ticks += command['stop'] - command['start']
            continue
        delta = command['start'] - command['target']
        lag = max(lag, abs(delta))
        samples.append({'at': command['start'], 'target': command['target'], 'delta': delta})
    return {'samples': samples, 'empty_ticks': empty_ticks, 'max_absolute_delta': lag,
            'free_slots': slots - budget['slots'], 'end': budget['stop']}


def reachability(data):
    """Return how far a completely idle load can advance this card."""
    fields = ('clock', 'slots', 'skip')
    reject_fields(data, fields)
    clock, slots, wide = constraints(data)
    commands, consumed = spacing(MAX_CLOCK - clock, wide, slots)
    return {'maximum_end': clock + consumed, 'commands_needed': len(commands),
            'at_clock_limit': clock + consumed == MAX_CLOCK}


def idle_budget(data):
    """Return the number of available programs implied by a pure idle span."""
    fields = ('clock', 'slots', 'skip', 'end')
    reject_fields(data, fields, ('end',))
    clock, slots, wide = constraints(data)
    end = nonnegative(data['end'], 'end', MAX_CLOCK)
    if end < clock:
        raise ValueError('idle end before current clock')
    ticks = end - clock
    max_advance = 255 if wide else 1
    instructions = (ticks + max_advance - 1) // max_advance
    loads = (instructions + slots - 1) // slots
    return {'ticks': ticks, 'minimum_instructions': instructions, 'minimum_loads': loads}
