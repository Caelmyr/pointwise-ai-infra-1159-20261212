"""Serialized transactions across CLI processes and HTTP clients."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import tempfile

from .schema import MAX_STATE, append, empty, encode, read_document


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / 'console.json'
        self.lock = self.directory / 'console.lock'

    @contextmanager
    def _lock(self, exclusive):
        with self.lock.open('a+b') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def _read(self):
        try:
            with self.path.open('rb') as handle:
                contents = handle.read(MAX_STATE + 1)
        except FileNotFoundError:
            return empty()
        return read_document(contents)

    def _write(self, obj):
        contents = encode(obj)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.directory, prefix='.console-', delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(contents)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
            directory_descriptor = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_descriptor)
            finally:
                os.close(directory_descriptor)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def inspect(self, action):
        with self._lock(False):
            return action(self._read())

    def mutate(self, action, subject, operation):
        with self._lock(True):
            obj = self._read()
            first = encode(obj)
            result = operation(obj)
            if encode(obj) != first:
                append(obj, action, subject)
                self._write(obj)
            return result


def trail(obj, after, limit):
    entries = [row for row in obj['trail'] if row['revision'] > after]
    entries = entries[:limit]
    oldest = obj['trail'][0]['revision'] if obj['trail'] else None
    return {'revision': obj['revision'], 'oldest': oldest, 'events': entries,
            'next_after': entries[-1]['revision'] if entries and entries[-1]['revision'] < obj['revision'] else None}
