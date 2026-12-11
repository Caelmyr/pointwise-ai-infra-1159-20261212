"""On-disk container shape and revision metadata for the replay console."""
import json

VERSION = 1
MAX_STATE = 32 * 1024 * 1024
MAX_TRAIL = 400


def empty():
    return {'version': VERSION, 'revision': 0, 'tapes': {}, 'orders': {}, 'cards': {},
            'runs': {}, 'requests': {}, 'trail': []}


def read_document(contents):
    if len(contents) > MAX_STATE:
        raise ValueError('work directory state exceeds size allowance')
    try:
        obj = json.loads(contents)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError('work directory state is unreadable') from error
    if not isinstance(obj, dict) or obj.get('version') != VERSION:
        raise ValueError('unrecognized work directory state format')
    if obj.keys() != empty().keys():
        raise ValueError('work directory state does not match schema')
    if type(obj['revision']) is not int or obj['revision'] < 0:
        raise ValueError('damaged revision number')
    if not isinstance(obj['trail'], list) or len(obj['trail']) > MAX_TRAIL:
        raise ValueError('damaged operation trail')
    if any(not isinstance(obj[key], dict) for key in ('tapes', 'orders', 'cards', 'runs', 'requests')):
        raise ValueError('damaged work index')
    return obj


def encode(obj):
    result = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                        allow_nan=False).encode() + b'\n'
    if len(result) > MAX_STATE:
        raise ValueError('work directory state exceeds size allowance')
    return result


def append(obj, action, subject):
    obj['revision'] += 1
    obj['trail'].append({'revision': obj['revision'], 'action': action, 'subject': subject})
    del obj['trail'][:-MAX_TRAIL]
