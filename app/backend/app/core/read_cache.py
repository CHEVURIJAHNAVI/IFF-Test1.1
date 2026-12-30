"""DB-mtime-aware in-memory read cache for deterministic read endpoints."""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
import threading
from typing import Any, Callable, Tuple

from app.db.state2_db import DEFAULT_DB_PATH

_LOCK = threading.Lock()
_CACHE: OrderedDict[Tuple[Any, ...], Any] = OrderedDict()
_MAX_ENTRIES = 128


def db_fingerprint(db_path: Path = DEFAULT_DB_PATH) -> Tuple[int, int]:
    """Return (mtime_ns, size) for the SQLite file; changes immediately on any DB write."""
    try:
        st = db_path.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return (0, 0)


def cached_read(namespace: str, key_parts: Tuple[Any, ...], loader: Callable[[], Any], db_path: Path = DEFAULT_DB_PATH) -> Any:
    """Return cached result when DB file fingerprint matches; recompute deterministically otherwise."""
    fp = db_fingerprint(db_path)
    full_key = (namespace, fp, key_parts)
    with _LOCK:
        if full_key in _CACHE:
            _CACHE.move_to_end(full_key)
            return _CACHE[full_key]
    value = loader()
    with _LOCK:
        _CACHE[full_key] = value
        _CACHE.move_to_end(full_key)
        while len(_CACHE) > _MAX_ENTRIES:
            _CACHE.popitem(last=False)
    return value


def invalidate_read_cache() -> None:
    """Clear all cached entries explicitly."""
    with _LOCK:
        _CACHE.clear()
