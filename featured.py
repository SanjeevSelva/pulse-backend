"""Which matches get alerts (the "covered" matches).

The free API plan covers about one match a day, so you choose it the day
before. The server picks the list up within a few minutes and tracks each
covered match on its own: one request when it's added, then nothing until
kickoff.

Stored in data/featured.json.
"""

import json
import threading
import time
from pathlib import Path

PATH = Path(__file__).parent / "data" / "featured.json"
# Finished matches stay listed (with their alerts) for a day, then drop off.
KEEP_FINISHED_SECONDS = 24 * 3600

_lock = threading.Lock()


def _load():
    try:
        return json.loads(PATH.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _save(entries):
    PATH.parent.mkdir(exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, indent=2))
    tmp.replace(PATH)


def entries():
    """Covered matches, without finished ones older than a day."""
    with _lock:
        now = time.time()
        return [e for e in _load()
                if not e.get("finished_at") or now - e["finished_at"] < KEEP_FINISHED_SECONDS]


def add(fixture_id):
    with _lock:
        items = _load()
        if any(e["fixture_id"] == fixture_id for e in items):
            return False
        items.append({"fixture_id": fixture_id, "added_at": time.time(), "finished_at": None})
        _save(items)
        return True


def remove(fixture_id):
    with _lock:
        items = _load()
        kept = [e for e in items if e["fixture_id"] != fixture_id]
        _save(kept)
        return len(kept) != len(items)


def mark_finished(fixture_id):
    with _lock:
        items = _load()
        for e in items:
            if e["fixture_id"] == fixture_id:
                e["finished_at"] = time.time()
        _save(items)


def is_featured(fixture_id):
    return any(e["fixture_id"] == fixture_id for e in entries())
