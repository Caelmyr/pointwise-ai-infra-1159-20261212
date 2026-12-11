"""Bounded accelerator probe packet format."""
from dataclasses import dataclass
import struct
import zlib

FRAME_SEPARATOR = 0
MAX_BLOCK = 255
MAX_BODY = 96
MAX_ENCODED = 112
VERSION = 1
HEADER = struct.Struct('<BBHB')
CHECKSUM = struct.Struct('<I')


@dataclass(frozen=True)
class Probe:
    channel: int
    tick: int
    vector: str

    def as_record(self):
        return {'channel': self.channel, 'tick': self.tick, 'vector': self.vector}


def parse_hex(text, *, maximum, label):
    if not isinstance(text, str) or len(text) % 2 or len(text) > maximum * 2:
        raise ValueError(f'{label} must be even hex within {maximum} bytes')
    if any(digit not in '0123456789abcdefABCDEF' for digit in text):
        raise ValueError(f'{label} contains non-hex digits')
    return bytes.fromhex(text)


def body_for(channel, tick, vector):
    if type(channel) is not int or not 0 <= channel <= 31:
        raise ValueError('channel outside device range')
    if type(tick) is not int or not 0 <= tick <= 65535:
        raise ValueError('tick outside packet range')
    vector = parse_hex(vector, maximum=MAX_BODY - HEADER.size - CHECKSUM.size, label='vector')
    if not vector:
        raise ValueError('empty vector')
    contents = HEADER.pack(VERSION, channel, tick, len(vector)) + vector
    return contents + CHECKSUM.pack(zlib.crc32(contents))


def decode_body(body):
    if len(body) < HEADER.size + CHECKSUM.size:
        raise ValueError('short body')
    version, channel, tick, count = HEADER.unpack_from(body)
    if version != VERSION:
        raise ValueError('unsupported packet version')
    if channel > 31:
        raise ValueError('channel outside device range')
    if not count or len(body) != HEADER.size + count + CHECKSUM.size:
        raise ValueError('incorrect vector length')
    expected, = CHECKSUM.unpack_from(body, len(body) - CHECKSUM.size)
    if expected != zlib.crc32(body[:-CHECKSUM.size]):
        raise ValueError('packet checksum mismatch')
    return Probe(channel, tick, body[HEADER.size:-CHECKSUM.size].hex())


def encode_blocks(body):
    """Commissioning encoder for a body within this protocol's size limit."""
    if not body or len(body) > MAX_BODY:
        raise ValueError('body outside encoded frame range')
    result = bytearray()
    for run in body.split(b'\x00'):
        result.append(len(run) + 1)
        result.extend(run)
    result.append(FRAME_SEPARATOR)
    return bytes(result)
