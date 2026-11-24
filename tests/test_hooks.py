"""End-to-end tests of the hook entry points with an isolated state dir."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
FIXTURE = ROOT / "tests" / "fixtures" / "basic.jsonl"


def run(script, payload, state, extra_env=None):
    env = dict(os.environ, XDG_STATE_HOME=str(state), CLAUDE_PLUGIN_OPTION_DRIFT_EVERY_N="0")
    env.pop("LEAN_SESSION_CHILD", None)
    env.update(extra_env or {})
    return subprocess.run([sys.executable, str(SCRIPTS / script)], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, timeout=30)


def sess_path(state, sid):
    return Path(state) / "lean-session" / "sessions" / (sid + ".json")


def write_status(state, sid, expires_at, ttl="1h", tokens=100000):
    p = Path(state) / "lean-session" / "sessions" / (sid + ".status.json")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"model": {"id": "claude-opus-5-5"},
                             "prompt_cache": {"expires_at": expires_at, "ttl": ttl, "recache_tokens_if_cold": tokens}}))


def base(sid, cwd, prompt="Build the cold-cache guard"):
    return {"session_id": sid, "cwd": cwd, "transcript_path": str(FIXTURE), "prompt": prompt}


def test_first_prompt_sets_goal_and_title():
    with tempfile.TemporaryDirectory() as st:
        r = run("prompt_submit.py", base("s1", st), st)
        assert r.returncode == 0, r.stderr
        out = json.loads(r.stdout)["hookSpecificOutput"]
        assert out["sessionTitle"] == "Build the cold-cache guard"
        assert json.loads(sess_path(st, "s1").read_text())["goal"] == "Build the cold-cache guard"


def test_warm_cache_passes():
    with tempfile.TemporaryDirectory() as st:
        write_status(st, "s2", time.time() + 600)
        assert run("prompt_submit.py", base("s2", st), st).returncode == 0


def test_cold_cache_blocks_once_then_passes_and_writes_handoff():
    with tempfile.TemporaryDirectory() as st:
        write_status(st, "s3", time.time() - 120)
        r = run("prompt_submit.py", base("s3", st), st, {"PATH": "/nonexistent"})
        assert r.returncode == 2
        assert "expired 2m ago" in r.stderr and "≈$" in r.stderr
        handoffs = list((Path(st) / "lean-session" / "handoffs").rglob("latest.md"))
        assert handoffs and "# Session handoff" in handoffs[0].read_text()
        assert run("prompt_submit.py", base("s3", st), st).returncode == 0  # override: resend passes


def test_stop_clears_override_and_records_last_stop():
    with tempfile.TemporaryDirectory() as st:
        p = sess_path(st, "s4")
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"override": True, "goal": "g"}))
        r = run("handoff.py", {"session_id": "s4", "cwd": st, "transcript_path": str(FIXTURE),
                               "last_assistant_message": "done"}, st)
        assert r.returncode == 0, r.stderr
        s = json.loads(p.read_text())
        assert "override" not in s and s["last_stop"] > time.time() - 10


def test_fallback_without_statusline_uses_last_stop():
    with tempfile.TemporaryDirectory() as st:
        p = sess_path(st, "s5")
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"goal": "g", "last_stop": time.time() - 4000}))
        r = run("prompt_submit.py", base("s5", st), st, {"PATH": "/nonexistent"})
        assert r.returncode == 2


def test_session_start_injects_handoff_and_inherits_goal():
    with tempfile.TemporaryDirectory() as st:
        run("handoff.py", {"session_id": "old", "cwd": st, "transcript_path": str(FIXTURE)}, st)
        s = json.loads(sess_path(st, "old").read_text()) if sess_path(st, "old").exists() else {}
        s["goal"] = "Ship M1"
        sess_path(st, "old").write_text(json.dumps(s))
        run("handoff.py", {"session_id": "old", "cwd": st, "transcript_path": str(FIXTURE)}, st)
        r = run("session_start.py", {"session_id": "new", "cwd": st, "source": "clear"}, st)
        out = json.loads(r.stdout)
        assert "Ship M1" in out["hookSpecificOutput"]["additionalContext"]
        r = run("prompt_submit.py", base("new", st, prompt="continue"), st)
        assert json.loads(sess_path(st, "new").read_text())["goal"] == "Ship M1"


def test_child_env_is_noop():
    with tempfile.TemporaryDirectory() as st:
        r = run("prompt_submit.py", base("s6", st), st, {"LEAN_SESSION_CHILD": "1"})
        assert r.returncode == 0 and r.stdout == "" and not sess_path(st, "s6").exists()


def test_statusline_renders_and_saves():
    with tempfile.TemporaryDirectory() as st:
        d = {"session_id": "s7", "model": {"display_name": "Opus 5.5"}, "effort": {"level": "medium"},
             "context_window": {"used_percentage": 42}, "cost": {"total_cost_usd": 1.234},
             "prompt_cache": {"expires_at": time.time() + 1800, "ttl": "1h"},
             "rate_limits": {"five_hour": {"used_percentage": 85, "resets_at": time.time() + 3600},
                             "seven_day": {"used_percentage": 20, "resets_at": time.time() + 200000}}}
        r = run("statusline.py", d, st)
        assert "Opus 5.5·medium" in r.stdout and "ctx 42%" in r.stdout and "$1.23" in r.stdout
        assert "cache 29m" in r.stdout or "cache 30m" in r.stdout
        assert "5h 85%" in r.stdout and "7d 20%" in r.stdout
        assert (Path(st) / "lean-session" / "sessions" / "s7.status.json").exists()


def test_malformed_state_never_breaks_the_hook():
    with tempfile.TemporaryDirectory() as st:
        p = Path(st) / "lean-session" / "sessions"
        p.mkdir(parents=True)
        (p / "s8.status.json").write_text(json.dumps({"prompt_cache": ["bad"], "model": "x"}))
        (p / "s8.json").write_text(json.dumps({"last_stop": "yesterday", "goal": 3}))
        r = run("prompt_submit.py", base("s8", st), st)
        assert r.returncode == 0 and "Traceback" not in r.stderr
        r = run("statusline.py", {"session_id": "s8", "cost": {"total_cost_usd": "x"}}, st)
        assert r.returncode == 0 and "Traceback" not in r.stderr


def test_own_handoff_is_not_reinjected():
    with tempfile.TemporaryDirectory() as st:
        run("handoff.py", {"session_id": "same", "cwd": st, "transcript_path": str(FIXTURE)}, st)
        r = run("session_start.py", {"session_id": "same", "cwd": st, "source": "clear"}, st)
        assert "additionalContext" not in r.stdout


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
