#!/usr/bin/env python3
"""Skip rebuilding an output whose inputs did not change (standard library only). The key is the content of the inputs, the options and
the code of the script, kept in a hidden file .<output name>.key next to it. `progress.py start --fresh` moves the work folder aside,
so a run from scratch never reuses anything."""
import hashlib
from pathlib import Path


def key(inputs, options=(), code=()):
    h = hashlib.sha256()
    for f in list(inputs) + [Path(__file__).parent / c for c in code]:
        p = Path(f)
        h.update(p.name.encode()); h.update(p.read_bytes() if p.is_file() else b"-")
    h.update(repr(list(options)).encode())
    return h.hexdigest()


def stamp(output):
    p = Path(output)
    return p.parent / f".{p.name}.key"


def current(output, k):
    s = stamp(output)
    return Path(output).exists() and s.exists() and s.read_text() == k


def save(output, k):
    stamp(output).write_text(k)
