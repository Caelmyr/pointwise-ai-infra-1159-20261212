"""Commissioning exercises use the same operations as field users."""
import random
from tempfile import TemporaryDirectory
from time import perf_counter

from .console import Console
from .wire.contracts import body_for, encode_blocks


def packet(channel=4, tick=0, vector='0764'):
    return encode_blocks(body_for(channel, tick, vector))


def ingest(invoke, tape, contents):
    invoke('feed', {'tape': tape, 'receipt': 'first', 'offset': 0, 'hex': contents.hex()})
    return invoke('close', {'tape': tape})


def demo(console):
    call = console.invoke
    capture = ingest(call, 'commissioning', packet() + packet(5, 1, '08'))
    job, card = 'startup', 'rack-a'
    order = call('order', {'job': job, 'tape': 'commissioning'})
    call('commission', {'card': card, 'slots': 3})
    pair = {'job': job, 'card': card}
    load = call('load', pair)
    receipt = call('pulse', {**pair, 'receipt': 'delivery', 'maximum': 3})
    effects = call('card-view', {'card': card})['history']
    if [row['tick'] for row in effects] != [0, 1]:
        raise RuntimeError('commissioning replay does not match card history')
    return {'capture': capture, 'order': order, 'load': load, 'receipt': receipt, 'effects': effects}


def bench(iterations):
    begin = perf_counter()
    probes = 0
    with TemporaryDirectory() as workspace:
        call = Console(workspace).invoke
        for run in range(iterations):
            record = ingest(call, f'tape-{run}', packet() + packet(5, 1, '08'))
            probes += record['accepted']
    if probes != iterations * 2:
        raise RuntimeError('benchmark lost commissioning samples')
    elapsed = perf_counter() - begin
    return {'iterations': iterations, 'probes': probes, 'seconds': round(elapsed, 6),
            'probes_per_second': round(probes / max(elapsed, 1e-9), 1)}


def faults(seed, iterations):
    randomizer = random.Random(seed)
    with TemporaryDirectory() as workspace:
        call = Console(workspace).invoke
        for run in range(iterations):
            count = randomizer.randrange(1, 40)
            damaged = bytes([count + 2]) + randomizer.randbytes(count).replace(b'\x00', b'\x01')
            record = ingest(call, f'fault-{run}', damaged + b'\x00' + packet())
            if record['accepted'] != 1 or record['rejected'] != 1:
                raise RuntimeError('fault replay did not recover at separator')
    return {'seed': seed, 'iterations': iterations, 'recovered': iterations, 'status': 'ok'}
