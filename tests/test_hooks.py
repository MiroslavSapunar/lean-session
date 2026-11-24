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
        assert "handoff from the previous session" not in r.stdout


def test_goal_uses_text_after_short_first_line_and_drops_table_chars():
    with tempfile.TemporaryDirectory() as st:
        prompt = "lets complete the plugin:\n│ Feature │ Status │\n├──┼──┤\n│ (c) gauge │ M2 │"
        run("prompt_submit.py", base("g1", st, prompt=prompt), st)
        goal = json.loads(sess_path(st, "g1").read_text())["goal"]
        assert goal == "lets complete the plugin: Feature Status (c) gauge M2", goal
        run("prompt_submit.py", base("g2", st, prompt="│──│\n├──┤"), st)
        assert "goal" not in json.loads(sess_path(st, "g2").read_text() if sess_path(st, "g2").exists() else "{}")


def test_continue_line_inherits_goal_even_with_more_text():
    with tempfile.TemporaryDirectory() as st:
        p = sess_path(st, "g3")
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"pending_goal": "Ship M2"}))
        run("prompt_submit.py", base("g3", st, prompt="continue\nand run the tests after"), st)
        assert json.loads(p.read_text())["goal"] == "Ship M2"


def test_stop_logs_turn_cost_delta():
    with tempfile.TemporaryDirectory() as st:
        sp = Path(st) / "lean-session" / "sessions" / "c1.status.json"
        sp.parent.mkdir(parents=True)
        for total in (0.5, 0.8):
            sp.write_text(json.dumps({"cost": {"total_cost_usd": total}, "effort": {"level": "medium"},
                                      "model": {"id": "claude-opus-5-5"}}))
            run("handoff.py", {"session_id": "c1", "cwd": st, "transcript_path": str(FIXTURE)}, st)
        rows = [json.loads(l) for l in (Path(st) / "lean-session" / "costs.jsonl").read_text().splitlines()]
        assert [r["turn_usd"] for r in rows] == [0.5, 0.3] and rows[1]["effort"] == "medium"
        sp.write_text(json.dumps({"cost": {"total_cost_usd": 0.1}}))  # counter reset
        run("handoff.py", {"session_id": "c1", "cwd": st, "transcript_path": str(FIXTURE)}, st)
        last = json.loads((Path(st) / "lean-session" / "costs.jsonl").read_text().splitlines()[-1])
        assert last["turn_usd"] == 0.1


def test_statusline_shows_cached_codex_limits():
    with tempfile.TemporaryDirectory() as st:
        bin_dir = Path(st) / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "codex"
        fake.write_text("#!/bin/sh\necho codex-cli 1.0.0\n")
        fake.chmod(0o755)
        cache = Path(st) / "lean-session" / "codex_limits.json"
        cache.parent.mkdir(parents=True)
        cache.write_text(json.dumps({"ts": time.time(), "windows": {
            "5h": {"used_percentage": 4, "resets_at": time.time() + 3600},
            "7d": {"used_percentage": 91, "resets_at": time.time() + 300000}}}))
        r = run("statusline.py", {"session_id": "x1", "model": {"display_name": "Opus"}}, st,
                {"PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]})
        rows = r.stdout.splitlines()
        assert len(rows) == 2 and rows[1].startswith("codex") and "5h 4%" in rows[1] and "7d 91%" in rows[1], rows
        r = run("statusline.py", {"session_id": "x1", "model": {"display_name": "Opus"}}, st, {"PATH": "/usr/bin:/bin"})
        assert "codex" not in r.stdout


def test_review_nudge_on_startup_until_marked():
    with tempfile.TemporaryDirectory() as st:
        r = run("session_start.py", {"session_id": "n1", "cwd": st, "source": "startup"}, st)
        assert "context-review" in json.loads(r.stdout)["systemMessage"]
        subprocess.run([sys.executable, str(SCRIPTS / "context_scan.py"), "--mark-reviewed"],
                       env=dict(os.environ, XDG_STATE_HOME=st), capture_output=True)
        r = run("session_start.py", {"session_id": "n1", "cwd": st, "source": "startup"}, st)
        assert "context-review" not in r.stdout


def test_delegate_line_only_when_codex_on_path():
    with tempfile.TemporaryDirectory() as st:
        bin_dir = Path(st) / "bin"
        bin_dir.mkdir()
        (bin_dir / "codex").write_text("#!/bin/sh\necho codex-cli 9.8.7\n")
        (bin_dir / "codex").chmod(0o755)
        path = str(bin_dir) + os.pathsep + "/usr/bin:/bin"
        r = run("session_start.py", {"session_id": "d1", "cwd": st, "source": "startup"}, st, {"PATH": path})
        assert "delegates available: codex 9.8.7" in r.stdout, r.stdout
        r = run("session_start.py", {"session_id": "d1", "cwd": st, "source": "startup"}, st, {"PATH": "/usr/bin:/bin"})
        assert "delegates available" not in r.stdout
        (bin_dir / "codex").write_text("#!/bin/sh\necho codex-cli 9.8.7 >&2; exit 1\n")
        r = run("session_start.py", {"session_id": "d2", "cwd": st, "source": "startup"},
                st, {"PATH": path})
        assert "delegates available: codex 9.8.7" in r.stdout  # cached for a day


def test_codex_refresh_times_out_and_backs_off():
    with tempfile.TemporaryDirectory() as st:
        bin_dir = Path(st) / "bin"
        bin_dir.mkdir()
        (bin_dir / "codex").write_text("#!/bin/sh\nsleep 30\n")  # never answers
        (bin_dir / "codex").chmod(0o755)
        env = dict(os.environ, XDG_STATE_HOME=st, PATH=str(bin_dir) + os.pathsep + os.environ["PATH"])
        code = ("import sys; sys.path.insert(0, %r); import codex_limits as c; "
                "c.query = (lambda q: (lambda timeout=20: q(timeout=1)))(c.query); c.refresh()") % str(SCRIPTS)
        t = time.time()
        subprocess.run([sys.executable, "-c", code], env=env, timeout=15)
        assert time.time() - t < 8
        cache = json.loads((Path(st) / "lean-session" / "codex_limits.json").read_text())
        assert cache.get("error") and not (Path(st) / "lean-session" / "codex_limits.refreshing").exists()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
