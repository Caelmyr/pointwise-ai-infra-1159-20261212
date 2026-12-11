"""Sparse-tick delivery planning.

A work order keeps the absolute capture ticks, which are usually not adjacent.
Two delivery strategies share one rule: place only ``sample`` instructions at
their original target tick and fill the empty ticks with ``idle`` (legacy
cards, one tick per slot) or compressed ``skip`` spans (cards advertising the
skip capability).  Empty ticks never produce observations, so they cannot be
mistaken for probe samples.

* ``legacy`` works on every card: single-tick instructions only, reaching a
  target over as many loads as the slot budget requires.
* ``skip-compressed`` requires ``skip=True``: each gap of two or more empty
  ticks becomes one ``skip`` slot, so the fixture pair (targets 0 and 3)
  fits in a single three-slot load.

Every load carries at most the card's slot count of instructions.
"""
from ..program.contracts import MAX_SKIP, idle, sample, skip, ticks_for


def gap_commands(gap, supports_skip):
    """Instructions that consume exactly ``gap`` empty ticks."""
    if gap < 0:
        raise ValueError('clock is past the requested target')
    commands = []
    remaining = gap
    while remaining:
        if supports_skip and remaining > 1:
            advance = min(remaining, MAX_SKIP)
            commands.append(skip(advance))
            remaining -= advance
        else:
            commands.append(idle())
            remaining -= 1
    return commands


def unreachable_reason(rows, index, clock, slots, supports_skip):
    """Explain why the next target cannot be reached from the current clock.

    Returns ``None`` when a window can make progress.  A legacy card advances
    at most ``slots`` ticks per load (one idle per slot), so a gap larger than
    that can never be crossed without the skip capability.
    """
    if index >= len(rows):
        return None
    gap = rows[index]['tick'] - clock
    if gap < 0:
        return None  # missed targets are handled by the controller
    if not supports_skip and gap >= slots:
        return (f"legacy card without skip can idle at most {slots} ticks per load, "
                f"but target tick {rows[index]['tick']} is {gap} ticks away from clock {clock}; "
                "commission a skip-capable card")
    return None


def window_for(rows, index, clock, slots, supports_skip):
    """Plan the next load window starting at the card's actual clock.

    Returns ``(commands, covered)`` where ``covered`` is the number of work
    order rows the window samples.  No command is emitted for a target tick the
    card has already passed; callers detect that separately.
    """
    commands, covered = [], 0
    for row in rows[index:]:
        gap = row['tick'] - clock
        if gap < 0:
            break
        filler = gap_commands(gap, supports_skip)
        candidate = commands + filler + [sample(row)]
        if len(candidate) > slots:
            break
        commands = candidate
        covered += 1
        clock = row['tick'] + 1
    return commands, covered


def strategy_name(supports_skip):
    return 'skip-compressed' if supports_skip else 'legacy'


def describe(supports_skip):
    if supports_skip:
        return {'strategy': 'skip-compressed',
                'hardware': 'card commissioned with skip=true',
                'filler': 'one skip slot per gap of 2-255 empty ticks, idle for a residual tick'}
    return {'strategy': 'legacy',
            'hardware': 'any commissioned card (skip=false supported)',
            'filler': 'one idle slot per empty tick; multiple loads allowed'}


def project_window(commands, clock, supports_skip):
    from ..program.service import project

    return project(commands, clock, supports_skip)


def load_cost(rows, clock, slots, supports_skip):
    """Total loads and instructions needed to deliver every remaining row."""
    loads = 0
    instructions = 0
    index = 0
    while index < len(rows):
        reason = unreachable_reason(rows, index, clock, slots, supports_skip)
        if reason is not None:
            raise ValueError(reason)
        commands, covered = window_for(rows, index, clock, slots, supports_skip)
        if not covered:
            raise ValueError('no command can reach the next target from this clock')
        for command in commands:
            clock += ticks_for(command, supports_skip)
        loads += 1
        instructions += len(commands)
        index += covered
    return {'loads': loads, 'instructions': instructions, 'final_clock': clock}
