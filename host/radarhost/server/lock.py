"""radard's lock file: while it runs it is the only program talking to the board (UI_PLAN.md §2, "one owner rule").
The direct CLI warns when a live radard holds the lock. Location: $RADARD_LOCK, else <tmp>/radard-<uid>.lock."""
import json
import os
import tempfile


def lock_path():
    uid = os.getuid() if hasattr(os, "getuid") else "user"
    return os.environ.get("RADARD_LOCK") or os.path.join(tempfile.gettempdir(), f"radard-{uid}.lock")


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def holder(path=None):
    """The running radard's {"pid", "url", "target"}, or None (no lock or a stale one)."""
    try:
        with open(path or lock_path()) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and _alive(int(d.get("pid", -1))) else None


def acquire(url, target, path=None):
    path = path or lock_path()
    h = holder(path)
    if h is not None and h["pid"] != os.getpid():
        raise RuntimeError(f"radard already running (pid {h['pid']}, {h['url']}, {h['target']})")
    with open(path, "w") as f:
        json.dump({"pid": os.getpid(), "url": url, "target": target}, f)
    return path


def release(path=None):
    path = path or lock_path()
    h = holder(path)
    if h is not None and h["pid"] == os.getpid():
        os.remove(path)
