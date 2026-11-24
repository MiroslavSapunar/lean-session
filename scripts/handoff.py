"""Rolling session handoff.

Stop hook (default): write handoff mechanically from the transcript, zero tokens.
--summarize <session_id> <transcript> <cwd>: append a Haiku summary (detached run).
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402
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
    sess = sess if sess is not None else common.load_session(sid)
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
    d = common.handoff_dir(cwd)
    d.mkdir(parents=True, exist_ok=True)
    path = d / (sid + ".md")
    path.write_text(text)
    (d / "latest.md").write_text(text)
    return path


def log_turn(sid, cwd, sess):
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
        "turn_usd": round(total - prev if total >= prev else total, 4),  # total < prev: counter reset "total_usd": round(total, 4),
        "cache_hit": pc.get("hit_ratio"), "ctx_pct": common._dict(st.get("context_window")).get("used_percentage"),
    }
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
    d = common.handoff_dir(cwd)
    with common.locked(sid):
        for name in (sid + ".md", "latest.md"):
            p = d / name
            if p.exists() and p.read_text().startswith("<!-- lean-session:" + sid + " -->"):
                body = p.read_text()
                head, sep, rest = body.partition("\n\n")
                p.write_text(head + sep + "## Summary\n" + out.strip() + "\n\n" + rest)


def main():
    if len(sys.argv) >= 5 and sys.argv[1] == "--summarize":
        summarize(sys.argv[2], sys.argv[3], sys.argv[4])
        return
    data = common.read_input()
    sid = data.get("session_id")
    if not sid:
        return
    with common.locked(sid):
        sess = common.load_session(sid)
        sess["last_stop"] = time.time()
        sess.pop("override", None)  # a completed turn means the cache is warm again
        log_turn(sid, data.get("cwd"), sess)
        common.save_session(sid, sess)
        write(sid, data.get("transcript_path"), data.get("cwd"), data.get("last_assistant_message"), sess)


if __name__ == "__main__":
    common.guarded(main)
