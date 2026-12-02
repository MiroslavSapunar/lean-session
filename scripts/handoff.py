"""Rolling session handoff.

Stop hook (default): write handoff mechanically from the transcript, zero tokens.
--summarize <session_id> <transcript> <cwd>: append a Haiku summary (detached run).
--done <session_id> <cwd>: goal reached; delete this session's handoff, stop rewriting it.
--task <session_id> <cwd> <NNN>: link this session to task NNN (adhoc.md → task-NNN.md).

Path: handoffs/<project>/task-NNN.md when the session works on a task, else adhoc.md.
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402
import tasks_menu  # noqa: E402
import transcript  # noqa: E402

SUMMARY_PROMPT = """You are writing a handoff note so a fresh session can continue this work.
Session goal: {goal}

From the conversation tail below, write at most 12 lines of markdown:
- **State:** what is done and verified
- **Decisions:** what was decided (and the consequence)
- **Next:** the single next step
No preamble.

--- conversation tail ---
{tail}"""


def write(sid, transcript_path, cwd, last_message=None, sess=None):
    """→ path written, or None (goal done, or no goal and no task: nothing worth handing off)."""
    sess = sess if sess is not None else common.load_session(sid)
    if sess.get("done") or not (sess.get("goal") or sess.get("task")):
        return None
    info = transcript.parse(transcript_path) if transcript_path else {}
    last = last_message or info.get("last_assistant") or ""
    lines = [
        "<!-- lean-session:" + sid + " -->",
        "# Session handoff",
        "",
        "- **Goal:** " + (sess.get("goal") or "(not set)"),
        "- **Updated:** " + datetime.now().strftime("%Y-%m-%d %H:%M"),
        "- **Resume (costly if cache is cold):** `claude --resume " + sid + "`",
        "- **Project:** " + (cwd or ""),
        "",
    ]
    if info.get("open_tasks"):
        lines += ["## Open tasks"] + ["- " + t for t in info["open_tasks"]] + [""]
    if info.get("files_touched"):
        lines += ["## Files touched"] + ["- " + f for f in info["files_touched"][-20:]] + [""]
    if info.get("user_prompts"):
        lines += ["## Last prompts"] + ["- " + p.replace("\n", " ")[:300] for p in info["user_prompts"]] + [""]
    if last:
        lines += ["## Last answer (trimmed)", last[:1500].strip(), ""]
    text = "\n".join(lines)
    path = common.handoff_path(cwd, sess.get("task"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def log_turn(sid, cwd, sess, transcript_path=None):
    """Append one row per finished turn to costs.jsonl (input for the M5 evaluation).
    Cost comes from the last status-line snapshot, so turn_usd can lag by a turn;
    per-goal sums stay exact."""
    st = common.load_status(sid)
    total = common._num(common._dict(st.get("cost")).get("total_cost_usd"))
    if total is None:
        return
    prev = common._num(sess.get("last_cost")) or 0.0
    sess["last_cost"] = total
    pc = common._dict(st.get("prompt_cache"))
    row = {
        "ts": round(time.time()), "sid": sid, "project": common.project_slug(cwd),
        "goal": sess.get("goal"), "prompt_n": sess.get("prompts"),
        "model": common._dict(st.get("model")).get("id"),
        "effort": common._dict(st.get("effort")).get("level"),
        "turn_usd": round(total - prev if total >= prev else total, 4),  # total < prev: counter reset
        "total_usd": round(total, 4),
        "cache_hit": pc.get("hit_ratio"), "ctx_pct": common._dict(st.get("context_window")).get("used_percentage"),
    }
    if transcript_path:
        row.update(transcript.last_turn(transcript_path))
    common.STATE.mkdir(parents=True, exist_ok=True)
    with open(common.STATE / "costs.jsonl", "a") as f:
        f.write(json.dumps(row) + "\n")


def summarize(sid, transcript_path, cwd):
    sess = common.load_session(sid)
    tail = transcript.excerpt(transcript_path, max_chars=20000)
    if not tail:
        return
    out = common.run_haiku(SUMMARY_PROMPT.format(goal=sess.get("goal") or "(not set)", tail=tail), timeout=90)
    if not out:
        return
    with common.locked(sid):
        sess = common.load_session(sid)
        p = common.handoff_path(cwd, sess.get("task"))
        if not sess.get("done") and p.exists() and p.read_text().startswith("<!-- lean-session:" + sid + " -->"):
            body = p.read_text()
            head, sep, rest = body.partition("\n\n")
            p.write_text(head + sep + "## Summary\n" + out.strip() + "\n\n" + rest)


def done(sid, cwd):
    with common.locked(sid):
        sess = common.load_session(sid)
        sess["done"] = True
        common.save_session(sid, sess)
    p = common.handoff_path(cwd, sess.get("task"))
    if p.exists():
        p.unlink()
    print("lean-session: goal done; handoff %s removed" % p.name)


def link_task(sid, cwd, num):
    with common.locked(sid):
        sess = common.load_session(sid)
        linked = tasks_menu.link(sess, cwd, num)
        if not linked:
            print("lean-session: %s is not an open task in TASKS.md" % num)
            return
        sess["goal"] = linked[0]
        sess.pop("done", None)
        common.save_session(sid, sess)
    adhoc, target = common.handoff_path(cwd), common.handoff_path(cwd, num)
    if adhoc.is_file() and adhoc.read_text().startswith("<!-- lean-session:" + sid + " -->"):
        adhoc.replace(target)
    print("lean-session: session linked to task %s; goal = %s" % (num, linked[0]))


def main():
    if len(sys.argv) >= 5 and sys.argv[1] == "--summarize":
        summarize(sys.argv[2], sys.argv[3], sys.argv[4])
        return
    if len(sys.argv) >= 5 and sys.argv[1] == "--task":
        link_task(sys.argv[2], sys.argv[3], sys.argv[4].zfill(3))
        return
    if len(sys.argv) >= 4 and sys.argv[1] == "--done":
        done(sys.argv[2], sys.argv[3])
        return
    data = common.read_input()
    sid = data.get("session_id")
    if not sid:
        return
    with common.locked(sid):
        sess = common.load_session(sid)
        sess["last_stop"] = time.time()
        sess.pop("override", None)  # a completed turn means the cache is warm again
        log_turn(sid, data.get("cwd"), sess, data.get("transcript_path"))
        if sess.get("task") and not sess.get("nudged") and data.get("cwd"):
            info = transcript.parse(data.get("transcript_path")) if data.get("transcript_path") else {}
            if tasks_menu.needs_nudge(sess, data.get("cwd"), info.get("files_touched")):
                sess["nudged"] = True
                sess["nudge"] = "task %s state not updated this session" % sess["task"]
        common.save_session(sid, sess)
        write(sid, data.get("transcript_path"), data.get("cwd"), data.get("last_assistant_message"), sess)


if __name__ == "__main__":
    common.guarded(main)
