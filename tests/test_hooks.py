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
sys.path.insert(0, str(SCRIPTS))
import transcript  # noqa: E402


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
        sess_path(st, "s3").write_text(json.dumps({"goal": "g"}))
        r = run("prompt_submit.py", base("s3", st), st, {"PATH": "/nonexistent"})
        assert r.returncode == 2
        assert "expired 2m ago" in r.stderr and "≈$" in r.stderr
        handoffs = list((Path(st) / "lean-session" / "handoffs").rglob("adhoc.md"))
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


def test_last_turn_shape_counts_since_typed_prompt():
    with tempfile.TemporaryDirectory() as st:
        t = Path(st) / "t.jsonl"
        a = lambda mid, tok, blocks: {"type": "assistant", "message": {"id": mid, "usage": {"output_tokens": tok}, "content": blocks}}
        bash = lambda c: {"type": "tool_use", "name": "Bash", "input": {"command": c}}
        lines = [{"type": "user", "message": {"content": "old prompt"}}, a("m0", 99, [bash("ls")]),
                 {"type": "user", "message": {"content": "new prompt"}},
                 a("m1", 40, [bash("codex exec 'x'")]), a("m1", 40, [{"type": "tool_use", "name": "Agent", "input": {}}]),
                 {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}]}},
                 a("m2", 10, [{"type": "text", "text": "done"}])]
        t.write_text("\n".join(json.dumps(l) for l in lines))
        assert transcript.last_turn(str(t)) == {"out_tok": 50, "tools": 2, "delegated": 2}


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


TASKS_HEAD = "# p tasks\n| # | Task | P | Status | Next (one line) |\n|---|------|---|--------|-----------------|\n"


def git(d, *args, when=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    if when:
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = "@%d +0000" % when
    subprocess.run(["git", "-C", str(d)] + list(args), check=True, capture_output=True, env=env)


def task_file(n, name):
    """A task file in templates/task.md shape; State / next step = 'state of NNN'."""
    body = "".join("\n## %s\n%s\n" % (s, "state of " + n if s == "State / next step" else "-")
                   for s in ("Goal", "Context", "Decisions", "Plan", "Acceptance", "State / next step", "Spin-offs"))
    return "# t#%s — %s\ncategory: c\n%s" % (n, name, body)


def task_repo(d):
    """005 is P3 and last touched 30 days ago; 004 is blocked; 006 has no file."""
    d = Path(d)
    (d / "tasks").mkdir(parents=True)
    old = time.time() - 30 * 86400
    git(d, "init", "-q")
    (d / "tasks" / "005_c_old.md").write_text(task_file("005", "old"))
    (d / "TASKS.md").write_text(TASKS_HEAD + "| 005 | [Old](tasks/005_c_old.md) | P3 | ready | — |\n")
    git(d, "add", "-A")
    git(d, "commit", "-qm", "old", when=old)
    for n, name in (("001", "a"), ("002", "b"), ("003", "c"), ("004", "d")):
        (d / "tasks" / ("%s_c_%s.md" % (n, name))).write_text(task_file(n, name))
    (d / "TASKS.md").write_text(TASKS_HEAD + "".join([
        "| 001 | [A](tasks/001_c_a.md) | P1 | ready | first |\n",
        "| 002 | [B](tasks/002_c_b.md) | P1 | active | second |\n",
        "| 003 | [C](tasks/003_c_c.md) | P2 | ready | third |\n",
        "| 004 | [D](tasks/004_c_d.md) | P1 | blocked(x) | — |\n",
        "| 005 | [Old](tasks/005_c_old.md) | P3 | ready | — |\n",
        "| 006 | no file | P2 | waiting-user | — |\n"]) + "\n## Ideas\n\n## Recently closed\n")
    git(d, "add", "-A")
    git(d, "commit", "-qm", "new")
    return d


def start(st, sid, cwd, source="startup"):
    r = run("session_start.py", {"session_id": sid, "cwd": str(cwd), "source": source}, st)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_menu_slots_order_and_neglected():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        out = start(st, "m1", d)
        lines = out["systemMessage"].splitlines()
        assert lines[1].startswith("1   002 B · P1 · second"), lines  # active before ready
        assert lines[2].startswith("2   001 A · P1 · first"), lines
        assert lines[3].startswith("3   005 Old · P3 · untouched 30d") and "neglected" in lines[3], lines
        assert "004" not in out["systemMessage"] and "006" not in out["systemMessage"]
        assert "note: 6 open tasks" in out["systemMessage"]
        assert "task rules" in out["hookSpecificOutput"]["additionalContext"]
        assert str(SCRIPTS / "tasks_lint.py") in out["hookSpecificOutput"]["additionalContext"]
        assert json.loads(sess_path(st, "m1").read_text())["menu"] == {"1": "002", "2": "001", "3": "005"}


def test_menu_third_slot_by_priority_when_nothing_neglected():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        r = run("session_start.py", {"session_id": "m2", "cwd": str(d), "source": "clear"}, st,
                {"CLAUDE_PLUGIN_OPTION_NEGLECT_AFTER_DAYS": "60"})
        lines = json.loads(r.stdout)["systemMessage"].splitlines()
        assert lines[3].startswith("3   003 C · P2 · third") and "neglected" not in lines[3], lines


def test_uncommitted_edit_counts_as_touched():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        with open(d / "tasks" / "005_c_old.md", "a") as f:
            f.write("edit\n")
        assert "neglected" not in start(st, "m3", d)["systemMessage"]


def test_pick_key_sets_task_goal_and_loads_state():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        start(st, "m4", d)
        before = (d / "TASKS.md").read_text()
        r = run("prompt_submit.py", base("m4", str(d), prompt="1"), st)
        out = json.loads(r.stdout)["hookSpecificOutput"]
        sess = json.loads(sess_path(st, "m4").read_text())
        assert sess["goal"] == d.name + "#002 — B" and sess["task"] == "002" and sess["task_next"] == "second"
        assert "state of 002" in out["additionalContext"]
        assert (d / "TASKS.md").read_text() == before  # picking never edits TASKS.md


def test_free_text_with_menu_asks_to_match_tasks():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        start(st, "m5", d)
        r = run("prompt_submit.py", base("m5", str(d), prompt="fix the tooltip font"), st)
        out = json.loads(r.stdout)["hookSpecificOutput"]
        assert "check TASKS.md" in out["additionalContext"]
        assert "task" not in json.loads(sess_path(st, "m5").read_text())


def test_menu_offers_c_for_fresh_handoff_and_c_continues_it():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        hd = hdir(st, d)
        hd.mkdir(parents=True)
        (hd / "latest.md").write_text("<!-- lean-session:old -->\n# Session handoff\n\n- **Goal:** fix statusline\n")
        out = start(st, "m6", d)
        assert "c   continue: fix statusline" in out["systemMessage"], out
        assert "confirm or set a new goal" not in out["hookSpecificOutput"]["additionalContext"]
        r = run("prompt_submit.py", base("m6", str(d), prompt="c"), st)
        assert json.loads(sess_path(st, "m6").read_text())["goal"] == "fix statusline"
        assert "# Session handoff" in json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]


def test_menu_without_git_uses_mtime():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = Path(w)
        (d / "tasks").mkdir()
        f = d / "tasks" / "001_c_a.md"
        f.write_text("# a\n")
        old = time.time() - 20 * 86400
        os.utime(f, (old, old))
        (d / "TASKS.md").write_text(TASKS_HEAD + "| 001 | [A](tasks/001_c_a.md) | P3 | ready | — |\n"
                                    "| 002 | B | P1 | ready | — |\n| 003 | C | P1 | ready | — |\n")
        msg = start(st, "m7", d)["systemMessage"]
        assert "untouched 20d" in msg and "001" in msg.splitlines()[3], msg


def hdir(st, d):
    import re
    return Path(st) / "lean-session" / "handoffs" / re.sub(r"[^A-Za-z0-9]+", "-", os.path.abspath(d)).strip("-")


def stop(st, sid, cwd):
    r = run("handoff.py", {"session_id": sid, "cwd": str(cwd), "transcript_path": str(FIXTURE)}, st)
    assert r.returncode == 0, r.stderr


def test_task_session_writes_task_handoff_and_menu_marks_it():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        start(st, "h1", d)
        run("prompt_submit.py", base("h1", str(d), prompt="2"), st)
        stop(st, "h1", d)
        assert (hdir(st, d) / "task-001.md").is_file() and not (hdir(st, d) / "adhoc.md").exists()
        msg = start(st, "h2", d, "clear")["systemMessage"]
        assert "2 ↺ 001 A" in msg and "c   continue" not in msg, msg
        r = run("prompt_submit.py", base("h2", str(d), prompt="2"), st)
        assert "handoff from its previous session" in json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]


def test_no_goal_writes_no_handoff():
    with tempfile.TemporaryDirectory() as st:
        stop(st, "h3", st)
        assert not hdir(st, st).exists() or not list(hdir(st, st).glob("*.md"))


def test_goal_done_deletes_handoff_and_stops_rewriting():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        start(st, "h4", d)
        run("prompt_submit.py", base("h4", str(d), prompt="1"), st)
        stop(st, "h4", d)
        f = hdir(st, d) / "task-002.md"
        assert f.is_file()
        env = dict(os.environ, XDG_STATE_HOME=st)
        out = subprocess.run([sys.executable, str(SCRIPTS / "handoff.py"), "--done", "h4", str(d)],
                             capture_output=True, text=True, env=env).stdout
        assert "task-002.md removed" in out and not f.exists()
        stop(st, "h4", d)
        assert not f.exists()


def test_session_start_tidies_handoffs():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        h = hdir(st, d)
        h.mkdir(parents=True)
        for name in ("latest.md", "some-sid.md", "task-002.md", "task-009.md"):
            (h / name).write_text("<!-- lean-session:x -->\n- **Goal:** g " + name + "\n")
        start(st, "h5", d)
        assert sorted(p.name for p in h.glob("*.md")) == ["adhoc.md", "task-002.md"]
        assert "latest.md" in (h / "adhoc.md").read_text()


def test_link_task_moves_adhoc_handoff():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        start(st, "k1", d)
        run("prompt_submit.py", base("k1", str(d), prompt="fix the C thing"), st)
        stop(st, "k1", d)
        assert (hdir(st, d) / "adhoc.md").is_file()
        env = dict(os.environ, XDG_STATE_HOME=st)
        out = subprocess.run([sys.executable, str(SCRIPTS / "handoff.py"), "--task", "k1", str(d), "3"],
                             capture_output=True, text=True, env=env).stdout
        assert "linked to task 003" in out, out
        assert (hdir(st, d) / "task-003.md").is_file() and not (hdir(st, d) / "adhoc.md").exists()
        sess = json.loads(sess_path(st, "k1").read_text())
        assert sess["task"] == "003" and sess["goal"] == d.name + "#003 — C"
        out = subprocess.run([sys.executable, str(SCRIPTS / "handoff.py"), "--task", "k1", str(d), "004x"],
                             capture_output=True, text=True, env=env).stdout
        assert "not an open task" in out


def test_stop_nudges_once_when_task_state_untouched():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        start(st, "k2", d)
        run("prompt_submit.py", base("k2", str(d), prompt="1"), st)  # task 002
        (d / "code.txt").write_text("x")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "work")
        stop(st, "k2", d)
        r = run("prompt_submit.py", base("k2", str(d), prompt="next thing"), st)
        assert "task 002 state not updated" in json.loads(r.stdout)["systemMessage"]
        stop(st, "k2", d)
        r = run("prompt_submit.py", base("k2", str(d), prompt="more"), st)
        assert "state not updated" not in r.stdout  # once per session


def test_no_nudge_when_next_cell_updated():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        start(st, "k3", d)
        run("prompt_submit.py", base("k3", str(d), prompt="1"), st)
        t = d / "TASKS.md"
        t.write_text(t.read_text().replace("| second |", "| second, part two |"))
        git(d, "commit", "-qam", "work")
        stop(st, "k3", d)
        r = run("prompt_submit.py", base("k3", str(d), prompt="next"), st)
        assert "state not updated" not in r.stdout


def test_no_tasks_hint_once_and_sweep_in_review_line():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        assert "no TASKS.md here" in start(st, "k4", w)["systemMessage"]
        r = run("session_start.py", {"session_id": "k5", "cwd": w, "source": "startup"}, st)
        assert "no TASKS.md" not in r.stdout
        d = task_repo(Path(w) / "p")
        assert "context-review + /lean-session:tasks sweep" in start(st, "k6", d)["systemMessage"]


def test_setup_check_once_per_version():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        legacy = Path(w) / "legacy"
        (legacy / "tasks").mkdir(parents=True)
        (legacy / "tasks" / "INDEX.md").write_text("# old index\n")
        out = start(st, "m1", legacy)
        assert "legacy tasks/INDEX.md here" in out["systemMessage"]
        assert "convert to that shape" in out["hookSpecificOutput"]["additionalContext"]
        assert "legacy" not in run("session_start.py", {"session_id": "m2", "cwd": str(legacy),
                                                        "source": "startup"}, st).stdout  # once per version
        marker = Path(st) / "lean-session" / "setup.json"
        m = json.loads(marker.read_text())
        m = {k: "0.0.1" for k in m}  # older plugin version → check runs again
        marker.write_text(json.dumps(m))
        assert "legacy tasks/INDEX.md" in start(st, "m3", legacy)["systemMessage"]
        d = task_repo(Path(w) / "p")
        t = d / "TASKS.md"
        t.write_text(t.read_text().replace("| P3 |", "| P9 |"))
        assert "tasks lint: 1 errors, 1 warnings" in start(st, "m4", d)["systemMessage"]
        assert "tasks lint" not in start(st, "m5", d).get("systemMessage", "")


def test_setup_check_carries_old_hint_marker():
    with tempfile.TemporaryDirectory() as st, tempfile.TemporaryDirectory() as w:
        sys.path.insert(0, str(SCRIPTS))
        import common
        old = Path(st) / "lean-session" / "tasks_hint.json"
        old.parent.mkdir(parents=True)
        old.write_text(json.dumps({common.project_slug(w): 1}))
        r = run("session_start.py", {"session_id": "m6", "cwd": w, "source": "startup"}, st)
        assert "no TASKS.md" not in r.stdout and not old.exists()
        assert common.project_slug(w) in json.loads((old.parent / "setup.json").read_text())


def test_menu_json_cli():
    with tempfile.TemporaryDirectory() as w:
        d = task_repo(w)
        out = json.loads(subprocess.run([sys.executable, str(SCRIPTS / "tasks_menu.py"), "--cwd", str(d)],
                                        capture_output=True, text=True).stdout)
        assert out["open"] == 6 and [s["num"] for s in out["slots"]] == ["002", "001", "005"]
        assert out["slots"][2]["neglected"] is True


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
