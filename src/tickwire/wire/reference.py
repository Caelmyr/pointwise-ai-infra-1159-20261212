"""Describe wire blocks without converting tape offsets to decoded offsets."""
from .contracts import MAX_ENCODED, parse_hex


def explain(tape_hex):
    tape = parse_hex(tape_hex, maximum=MAX_ENCODED + 1, label='single packet')
    if not tape.endswith(b'\x00') or b'\x00' in tape[:-1]:
        raise ValueError('expected exactly one delimited packet')
    payload = tape[:-1]
    parts = []
    position = 0
    decoded = 0
    while position < len(payload):
        stop = position + payload[position]
        if stop > len(payload):
            raise ValueError('short zero-separated block')
        parts.append({'code_at': position, 'literal_span': [position + 1, stop],
                      'decoded_start': decoded, 'zero_before_next': stop < len(payload)})
        decoded += stop - position - 1 + (stop < len(payload))
        position = stop
    return {'blocks': parts, 'body_bytes': decoded, 'separator': len(payload)}


def decode_with_layout(data):
    """A single-packet commissioning view, independent of any open capture."""
    from .service import unpack_packet

    tape_hex = data['hex']
    geometry = explain(tape_hex)
    if not geometry['blocks']:
        raise ValueError('separator does not carry a packet')
    packet = bytes.fromhex(tape_hex)[:-1]
    probe = unpack_packet(packet)
    skipped = sum(row['zero_before_next'] for row in geometry['blocks'])
    return {'probe': probe.as_record(), 'encoded_bytes': len(packet),
            'literal_bytes': geometry['body_bytes'] - skipped, 'implicit_zeroes': skipped}


def vector_origin(data):
    """Locate the source of each vector byte in a validated single packet."""
    checked = decode_with_layout(data)
    layout = explain(data['hex'])
    start = 5
    stop = start + len(checked['probe']['vector']) // 2
    origins = []
    for part in layout['blocks']:
        left, right = part['literal_span']
        decoded_start = part['decoded_start']
        right_decoded = decoded_start + right - left
        for position in range(max(start, decoded_start), min(stop, right_decoded)):
            origins.append({'index': position - start, 'source': left + position - decoded_start})
        if part['zero_before_next'] and start <= right_decoded < stop:
            origins.append({'index': right_decoded - start, 'implicit_before': right})
    return {'probe': checked['probe'], 'origins': origins}
