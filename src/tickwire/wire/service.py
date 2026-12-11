"""Receipt-oriented stream scanning, with spans in the transported tape.

Wire frames are adjacent nonzero blocks followed by a single ``0x00``
separator; implicit zeroes are inserted into the decoded body between blocks
and never appear as wire bytes.  A capture may be cut at any byte (inside a
block, on an empty block or right before a separator), so raw fragments are
carried verbatim across reads.  Nothing is published before the separator and
a bad frame is rejected at its separator, keeping the original tape span and
letting the next frame recover cleanly.
"""
from dataclasses import dataclass

from .contracts import MAX_BODY, MAX_ENCODED, decode_body, parse_hex


@dataclass
class TapeCursor:
    start: int = 0
    offset: int = 0
    prefix: str = ''
    overflow: bool = False

    @classmethod
    def restore(cls, record):
        cursor = cls(**record)
        if cursor.start < 0 or cursor.offset < cursor.start:
            raise ValueError('invalid tape cursor range')
        parse_hex(cursor.prefix, maximum=MAX_ENCODED, label='frame prefix')
        if cursor.overflow and cursor.prefix:
            raise ValueError('overflow cursor cannot hold a prefix')
        if not cursor.overflow and len(cursor.prefix) // 2 != cursor.offset - cursor.start:
            raise ValueError('prefix does not cover cursor range')
        return cursor

    def export(self):
        return vars(self).copy()


def unpack_packet(encoded):
    body = bytearray()
    index = 0
    while index < len(encoded):
        code = encoded[index]
        stop = index + code
        if code == 0 or stop > len(encoded):
            raise ValueError('short zero-separated block')
        body.extend(encoded[index + 1:stop])
        # Implicit zero between two nonzero blocks; the last block's transport
        # separator does not contribute a zero.
        if stop < len(encoded):
            body.append(0)
        if len(body) > MAX_BODY:
            raise ValueError('decoded packet exceeds limit')
        index = stop
    return decode_body(body)


def read_prefix(cursor, chunk):
    # Inspect complete capture blocks and carry incomplete raw fragments.  The
    # raw prefix survives any cut: a zero always closes a frame, any other byte
    # extends the block run, so restarted feeds decode identically to the tape
    # read in one pass.
    prefix = bytearray.fromhex(cursor.prefix)
    accepted, rejected = [], []
    for index, value in enumerate(chunk):
        end = cursor.offset + index + 1
        if value == 0:
            span = [cursor.start, end]
            if cursor.overflow:
                rejected.append({'span': span, 'reason': 'encoded packet exceeds limit'})
            elif prefix:
                try:
                    probe = unpack_packet(prefix)
                except ValueError as error:
                    rejected.append({'span': span, 'reason': str(error)})
                else:
                    accepted.append({**probe.as_record(), 'span': span})
            prefix.clear()
            cursor.start, cursor.overflow = end, False
        elif not cursor.overflow:
            if len(prefix) == MAX_ENCODED:
                cursor.overflow = True
                prefix.clear()
            else:
                prefix.append(value)
    cursor.offset += len(chunk)
    cursor.prefix = prefix.hex()
    return accepted, rejected


def scan(checkpoint, chunk):
    cursor = TapeCursor.restore(checkpoint)
    accepted, rejected = read_prefix(cursor, chunk)
    return cursor.export(), accepted, rejected


def end_of_tape(checkpoint):
    cursor = TapeCursor.restore(checkpoint)
    if cursor.start < cursor.offset:
        return [{'span': [cursor.start, cursor.offset], 'reason': 'unterminated packet'}]
    return []
