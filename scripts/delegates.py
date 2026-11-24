"""(b) Detect local delegate CLIs from delegates/*.json; cached for a day.

  python3 delegates.py          print JSON of available delegates (+ limits)
  summary_line()                one line for SessionStart context, or None
"""
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import codex_limits  # noqa: E402
import common  # noqa: E402

ADAPTERS = Path(__file__).resolve().parent.parent / "delegates"
CACHE = common.STATE / "delegates.json"
MAX_AGE = 86400
LIMIT_READERS = {"codex_limits": codex_limits.cached}


def adapters():
    out = []
    for p in sorted(ADAPTERS.glob("*.json")):
        try:
            a = json.loads(p.read_text())
            if isinstance(a, dict) and a.get("name") and a.get("detect"):
                a["adapter"] = str(p)
                out.append(a)
        except Exception:
            continue
    return out


def detect(a):
    cmd = a["detect"]
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    m = re.search(a.get("version_regex") or r"(\S+)", r.stdout + r.stderr)
    return {"name": a["name"], "version": m.group(1) if m else "?", "adapter": a["adapter"]}


def available(refresh=False):
    """Per-adapter cache: each adapter is re-detected only when its own entry is
    older than MAX_AGE or its JSON changed; a missing binary is dropped at once."""
    cache = common._dict(common._read_json(CACHE).get("adapters"))
    now, found, new_cache = time.time(), [], {}
    for a in adapters():
        key = a["adapter"]
        sig = Path(key).stat().st_mtime
        entry = common._dict(cache.get(key))
        if (refresh or now - (common._num(entry.get("ts")) or 0) > MAX_AGE or entry.get("sig") != sig
                or not isinstance(entry.get("result", {}), (dict, type(None)))):
            entry = {"ts": now, "sig": sig, "result": detect(a)}
        new_cache[key] = entry
        res = entry.get("result")
        if isinstance(res, dict) and shutil.which(a["detect"][0]):
            found.append(res)
    if new_cache != cache:
        common._write_json(CACHE, {"adapters": new_cache})
    return found


def limits(name):
    a = next((a for a in adapters() if a["name"] == name), {})
    reader = LIMIT_READERS.get(a.get("limits"))
    data = reader() if reader else None
    return common._dict((data or {}).get("windows"))


def summary_line():
    found = available()
    if not found:
        return None
    parts = []
    for d in found:
        win = limits(d["name"])
        lim = ", ".join("{} {:.0f}%".format(k, float(v["used_percentage"])) for k, v in win.items()
                        if common._num(common._dict(v).get("used_percentage")) is not None)
        parts.append("{} {}{}".format(d["name"], d["version"], " (" + lim + " used)" if lim else ""))
    return ("lean-session: delegates available: " + "; ".join(parts)
            + ". For bulk/mechanical bounded work use /lean-session:delegate.")


if __name__ == "__main__":
    found = available(refresh="--refresh" in sys.argv)
    print(json.dumps([dict(d, limits=limits(d["name"])) for d in found], indent=1))
