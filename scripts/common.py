"""Shared helpers for lean-session hooks. Python 3.8+, stdlib only."""
import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "lean-session"
CHILD_ENV = "LEAN_SESSION_CHILD"

# $/MTok base input price; cache write = base * 1.25 (5m TTL) or * 2 (1h TTL).
INPUT_PRICE = {"fable": 8.0, "opus": 4.0, "sonnet": 2.0, "haiku": 0.10}


def is_child():
    return os.environ.get(CHILD_ENV) == "1"


def read_input():
    try:
        data = json.load(sys.stdin)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def option(key, default):
    raw = os.environ.get("CLAUDE_PLUGIN_OPTION_" + key.upper())
    if raw in (None, ""):
        return default
    try:
        return type(default)(float(raw)) if isinstance(default, (int, float)) else raw
    except ValueError:
        return default


def _read_json(path):
    try:
        data = json.loads(Path(path).read_text())
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def _dict(v):
    return v if isinstance(v, dict) else {}


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


@contextlib.contextmanager
def locked(sid):
    """Serialise read-modify-write of one session's state across hook processes."""
    try:
        import fcntl
    except ImportError:  # not POSIX; best effort
        yield
        return
    lock = STATE / "sessions" / ((sid or "_") + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def guarded(main):
    """A hook must never break the session: any error → silent exit 0.
    SystemExit (the intentional exit 2) passes through."""
    if is_child():
        return
    try:
        main()
    except Exception:
        sys.exit(0)


# Hook-owned session state (goal, counters, override). Status-line state lives
# in a separate file so the two writers never race on one file.
def session_file(sid):
    return STATE / "sessions" / (sid + ".json")


def status_file(sid):
    return STATE / "sessions" / (sid + ".status.json")


def load_session(sid):
    return _read_json(session_file(sid)) if sid else {}


def save_session(sid, data):
    if sid:
        _write_json(session_file(sid), data)


def load_status(sid):
    return _read_json(status_file(sid)) if sid else {}


def save_status(sid, data):
    if sid:
        _write_json(status_file(sid), data)


def project_slug(cwd):
    return re.sub(r"[^A-Za-z0-9]+", "-", os.path.abspath(cwd or ".")).strip("-") or "root"


def handoff_dir(cwd):
    return STATE / "handoffs" / project_slug(cwd)


def handoff_path(cwd, task=None):
    """One handoff per task (task-NNN.md), plus one ad-hoc handoff per project."""
    return handoff_dir(cwd) / ("task-%s.md" % task if task else "adhoc.md")


def handoff_goal(text):
    return next((l.split("**Goal:**", 1)[1].strip() for l in text.splitlines() if "**Goal:**" in l), "")


def to_epoch(value):
    """Accept epoch seconds/ms or an ISO-8601 string."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value / 1000.0 if value > 1e11 else float(value)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def ttl_seconds(ttl):
    return {"5m": 300, "1h": 3600}.get(str(ttl), 3600)


def cache_state(sid, sess=None):
    """Return dict(cold, expired_for, tokens, usd) using the status-line's real
    expiry, else last Stop time + last known TTL."""
    now = time.time()
    st = load_status(sid)
    pc = _dict(st.get("prompt_cache"))
    exp = to_epoch(pc.get("expires_at"))
    if exp is None:
        sess = _dict(sess) if sess is not None else load_session(sid)
        last = to_epoch(sess.get("last_stop"))
        if not last:
            return {"cold": False}
        exp = last + ttl_seconds(pc.get("ttl") or sess.get("ttl"))
    tokens = _num(pc.get("recache_tokens_if_cold")) or _num(_dict(st.get("context_window")).get("total_input_tokens"))
    usd = None
    if tokens:
        model = str(_dict(st.get("model")).get("id") or "").lower()
        price = next((p for k, p in INPUT_PRICE.items() if k in model), 4.0)
        mult = 2.0 if str(pc.get("ttl")) == "1h" else 1.25
        usd = tokens / 1e6 * price * mult
    return {"cold": now > exp, "expired_for": now - exp, "tokens": tokens, "usd": usd}


def run_haiku(prompt, timeout):
    """One-shot headless Haiku call; never re-triggers our hooks. None on failure."""
    env = dict(os.environ, **{CHILD_ENV: "1"})
    try:
        r = subprocess.run(
            ["claude", "-p", "--model", "haiku", "--no-session-persistence", "--tools", ""],
            input=prompt, capture_output=True, text=True, timeout=timeout, env=env,
        )
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None
    except Exception:
        return None


def emit(obj):
    sys.stdout.write(json.dumps(obj))
