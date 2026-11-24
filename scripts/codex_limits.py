"""Codex plan limits via `codex app-server` (account/rateLimits/read).

  python3 codex_limits.py --refresh   query codex (~1s) and write the cache
  cached()                            read the cache; start a detached refresh if stale
"""
import json
import os
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402

CACHE = common.STATE / "codex_limits.json"
STAMP = common.STATE / "codex_limits.refreshing"
MAX_AGE = 600
REFRESH_GRACE = 60


def query(timeout=20):
    p = subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL)
    try:
        for msg in ({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "lean-session", "version": "0"}}},
                    {"method": "initialized"},
                    {"id": 2, "method": "account/rateLimits/read", "params": None}):
            p.stdin.write((json.dumps(msg) + "\n").encode())
        p.stdin.flush()
        end, buf = time.time() + timeout, b""
        while time.time() < end:
            ready, _, _ = select.select([p.stdout], [], [], max(end - time.time(), 0))
            if not ready:
                break
            chunk = os.read(p.stdout.fileno(), 65536)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                if isinstance(m, dict) and m.get("id") == 2:
                    return common._dict(common._dict(m.get("result")).get("rateLimits"))
    finally:
        p.kill()
        try:
            p.wait(timeout=5)
        except Exception:
            pass
    return None


def refresh():
    try:
        _refresh()
    finally:
        try:
            STAMP.unlink()
        except FileNotFoundError:
            pass


def _refresh():
    rl = query()
    if not rl:  # record the attempt (retry after MAX_AGE, not every call); show no stale numbers
        common._write_json(CACHE, {"ts": time.time(), "error": True})
        return
    windows = {}
    for key in ("primary", "secondary"):
        w = common._dict(rl.get(key))
        mins = common._num(w.get("windowDurationMins"))
        if mins and common._num(w.get("usedPercent")) is not None:
            label = "5h" if mins <= 300 else "7d" if mins >= 10080 else "{}h".format(int(mins // 60))
            windows[label] = {"used_percentage": w["usedPercent"], "resets_at": w.get("resetsAt")}
    common._write_json(CACHE, {"ts": time.time(), "windows": windows,
                               "reached": rl.get("rateLimitReachedType")})


def _claim():
    """Atomically take the refresh slot; a stamp older than REFRESH_GRACE is stale."""
    STAMP.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            os.close(os.open(str(STAMP), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return True
        except FileExistsError:
            try:
                if time.time() - STAMP.stat().st_mtime < REFRESH_GRACE:
                    return False
                STAMP.unlink()
            except FileNotFoundError:
                pass
    return False


def cached():
    """Cached limits or None. Never blocks; no-op when codex isn't installed."""
    if not shutil.which("codex"):
        return None
    data = common._read_json(CACHE)
    now = time.time()
    if now - (common._num(data.get("ts")) or 0) > MAX_AGE and _claim():
        subprocess.Popen([sys.executable, os.path.abspath(__file__), "--refresh"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    return data or None


if __name__ == "__main__":
    if "--refresh" in sys.argv:
        common.guarded(refresh)
