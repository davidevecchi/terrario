"""One cache root shared by every app: DEM source files, Geofabrik extracts, Overpass tiles.

usage() is the Settings' "Cached data": disk use per kind of data, the budget, and
the downloads in progress in every process that uses the cache (each process lists
its own in CACHE_ROOT/.downloads/<pid>.json). trim() keeps the cache within the budget.
"""
import json
import os
import re
import threading
import time
from pathlib import Path

CACHE_ROOT = Path(os.environ.get("MAPENGINE_CACHE_DIR") or Path.home() / ".cache" / "mapengine")
ENGINE_DIRS = ("dem", "osm")  # per kind of data inside; any other top folder is an app's, one kind
BUDGET = 8 * 10 ** 9  # bytes on disk; trim() deletes the least recently used files past it
KEEP_S = 600  # files used this recently are in use: trim() never deletes them
STATUS_S = 0.5  # a process rewrites its download list at most this often


def kind(rel):
    """The kind of data of a cache-relative path: its folder under dem/ or osm/ (e.g.
    "dem/pat05"), else its top folder (an app's, e.g. "anchors"). Versions of one folder
    named with an 8-hex hash suffix are one kind."""
    parts = Path(rel).parts
    return re.sub(r"_[0-9a-f]{8}$", "", "/".join(parts[:2] if parts[0] in ENGINE_DIRS and len(parts) > 1 else parts[:1]))


def _files():
    """(path, stat) of every cache file; the download lists excluded, symlinks not followed."""
    for d, dirs, names in os.walk(CACHE_ROOT):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for f in names:
            p = os.path.join(d, f)
            try:
                yield p, os.lstat(p)
            except FileNotFoundError:  # deleted meanwhile
                pass


def usage():
    """{"items": [{"id", "bytes", "files"}] largest first, "total", "budget", "downloads"}:
    the cache's disk use (blocks, as du) and file count per kind of data (empty files,
    the "missing" markers, not counted), and downloads() now."""
    rows = {}
    for p, st in _files():
        row = rows.setdefault(kind(os.path.relpath(p, CACHE_ROOT)), {"bytes": 0, "files": 0})
        row["bytes"] += st.st_blocks * 512
        row["files"] += st.st_size > 0
    items = [{"id": k, **v} for k, v in sorted(rows.items(), key=lambda kv: -kv[1]["bytes"])]
    return {"items": items, "total": sum(r["bytes"] for r in rows.values()), "budget": BUDGET, "downloads": downloads()}


def trim(budget=BUDGET):
    """Delete the least recently used files (last read or written) until the cache
    is within budget; files in flight (.part, .tmp) and used in the last KEEP_S stay.
    Returns the bytes freed.
    ponytail: atime as the filesystem keeps it (relatime: at most daily); log reads if
    that evicts hot files."""
    files = [(max(st.st_atime, st.st_mtime), st.st_blocks * 512, p) for p, st in _files()]
    over, freed, now = sum(b for _, b, _ in files) - budget, 0, time.time()
    for t, b, p in sorted(files):
        if freed >= over or now - t < KEEP_S:
            break
        name = os.path.basename(p)
        if b and ".part" not in name and ".tmp" not in name:
            try:
                os.remove(p)
                freed += b
            except FileNotFoundError:
                pass
    return freed


# ---- downloads in progress ----

_downloads = {}  # this process's: id(Download) -> row
_lock = threading.Lock()
_written = 0.0


def _publish(force=False):
    """Rewrite this process's download list (none: no file), at most every STATUS_S."""
    global _written
    with _lock:  # file I/O inside: a later list never loses to an earlier one
        now = time.time()
        if not force and now - _written < STATUS_S:
            return
        _written = now
        path = CACHE_ROOT / ".downloads" / f"{os.getpid()}.json"
        if not _downloads:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(list(_downloads.values())))
        tmp.replace(path)


class Download:
    """A download into dest (a cache path) of `total` bytes (None: unknown), listed
    by downloads() while the `with` block runs; add() counts the bytes received."""

    def __init__(self, dest, total=None, done=0):
        """done: the bytes a resumed download already has (not in its speed)."""
        try:
            rel = Path(dest).relative_to(CACHE_ROOT)
            row_id = kind(rel)
        except ValueError:  # not in the cache
            row_id = Path(dest).name
        self.row = {"id": row_id, "file": Path(dest).name, "done": done, "d0": done, "total": total, "t0": time.time()}

    def __enter__(self):
        with _lock:
            _downloads[id(self)] = self.row
        _publish(True)
        return self

    def add(self, n):
        with _lock:
            self.row["done"] += n
        _publish()

    def __exit__(self, *exc):
        with _lock:
            del _downloads[id(self)]
        _publish(True)


class Stopped(Exception):
    """A read that its stop() ended; .data: the bytes so far."""

    def __init__(self, data=b""):
        super().__init__("stopped")
        self.data = data


def read(resp, dest, stop=None, head=b""):
    """The body of an HTTP response for dest, read in chunks as a Download. head: the
    bytes of a paused download that this response (to a Range request) continues, put
    in front. Raises Stopped once stop() is true (checked after each chunk)."""
    total = resp.headers.get("Content-Length")
    chunks = [head]
    with Download(dest, len(head) + int(total) if total else None, len(head)) as d:
        while chunk := resp.read(2 ** 16):
            chunks.append(chunk)
            d.add(len(chunk))
            if stop and stop():
                raise Stopped(b"".join(chunks))
    return b"".join(chunks)


def downloads():
    """[{"id", "file", "done", "total", "speed"}]: every process's downloads in
    progress; speed: the mean since it started, in bytes/s. The lists of processes
    that ended are deleted (os.kill(pid, 0): POSIX)."""
    out, now = [], time.time()
    folder = CACHE_ROOT / ".downloads"
    for f in folder.glob("*.json") if folder.is_dir() else ():
        try:
            os.kill(int(f.stem), 0)
        except ProcessLookupError:
            f.unlink(missing_ok=True)
            continue
        except (PermissionError, ValueError):
            pass
        try:
            rows = json.loads(f.read_text())
        except (OSError, ValueError):  # replaced meanwhile
            continue
        for r in rows:
            r["speed"] = (r["done"] - r.pop("d0", 0)) / max(now - r.pop("t0"), 1e-3)
            out.append(r)
    return out
