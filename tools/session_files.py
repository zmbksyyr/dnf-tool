"""Shared helpers for acceptance session files.

Every tool writes its private JSON records the same way and hashes inputs the
same way; keeping the two operations here means a formatting or block-size
change is one edit, not six.
"""
import hashlib
import json


def save_json(path, value, *, ensure_ascii=False):
    path.write_text(json.dumps(value, ensure_ascii=ensure_ascii, indent=2), encoding="utf-8")


def file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def bytes_sha256(blob):
    return hashlib.sha256(blob).hexdigest()
