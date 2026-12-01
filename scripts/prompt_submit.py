"""UserPromptSubmit: (d) cold-cache guard, then (e) goal capture + drift check.

One entry point so the order is fixed: a blocked prompt never counts toward the goal.
"""
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402
import handoff  # noqa: E402
import tasks_lint  # noqa: E402
import tasks_menu  # noqa: E402

CONTINUE_WORDS = {"continue", "go", "go on", "next", "yes", "ok", "proceed", "resume", "seguir", "sigue", "dale"}

DRIFT_PROMPT = """Session goal: {goal}
New request: {prompt}

Is the new request part of, or a direct step toward, the session goal?
Answer exactly one line: "IN" or "OUT: <reason in under 12 words>"."""


def goal_text(prompt, limit=200):
    """Whole prompt, flattened: a short first line ("do this:") needs what follows it.
    Table/box-drawing characters from pasted output are dropped."""
    text = re.sub(r"[\u2500-\u257f]+", " ", prompt)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut + "…"


def cold_guard(data, sid, sess):
    if sess.get("override"):
        return False
    cs = common.cache_state(sid, sess)
    if not cs.get("cold"):
        return False
    cwd = data.get("cwd")
    path = handoff.write(sid, data.get("transcript_path"), cwd, sess=sess)
    subprocess.Popen(
        [sys.executable, str(Path(__file__).parent / "handoff.py"), "--summarize", sid,
         data.get("transcript_path") or "", cwd or ""],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    sess["override"] = True
    common.save_session(sid, sess)
    mins = int(cs.get("expired_for", 0) // 60)
    cost = ""
    if cs.get("tokens"):
        cost = " Rebuilding costs ~{:,} tokens".format(int(cs["tokens"]))
        if cs.get("usd") is not None:
            cost += " (≈${:.2f})".format(cs["usd"])
        cost += "."
    sys.stderr.write(
        "lean-session: prompt cache expired {}m ago.{}\n"
        "{}\n"
        "→ /clear to start fresh (the handoff is loaded automatically), "
        "or press ↑ and resend to continue this session anyway.\n".format(
            mins, cost, "Handoff written: {}".format(path) if path else "No handoff (goal done).")
    )
    return True


def menu_pick(data, sess, prompt):
    """First prompt against the session-start menu → (goal, context) or (None, context)."""
    menu = sess.get("menu")
    if not isinstance(menu, dict):
        return None, ""
    key = prompt.strip().lower()
    cwd = data.get("cwd") or ""
    if menu.get(key) == "adhoc":
        try:
            text = Path(sess.get("handoff_path") or "").read_text()
        except Exception:
            return None, ""
        goal = common.handoff_goal(text)
        return goal or None, "lean-session: continuing the ad-hoc handoff below.\n\n" + text
    if key in menu:
        linked = tasks_menu.link(sess, cwd, menu[key])
        if linked:
            goal, row = linked
            ctx = "lean-session: working on task {} ({}).".format(row["num"], row["file"] or "no task file yet")
            state = tasks_menu.state_section(Path(cwd) / row["file"]) if row["file"] else ""
            if state:
                ctx += " Its State / next step:\n" + state
            hp = common.handoff_path(cwd, row["num"])
            max_age = float(common.option("handoff_max_age_days", 7)) * 86400
            if hp.is_file() and time.time() - hp.stat().st_mtime < max_age:
                ctx += "\n\nThis task's handoff from its previous session (mechanical, may be stale vs the task file):\n\n" + hp.read_text()[:200_000]
            return goal, ctx
    return None, ("lean-session: check TASKS.md — if this goal matches an open task or idea, "
                  "say which in one line; for a task, offer `/lean-session:goal task <NNN>` to link "
                  "this session to it.")


def goal_step(data, sid, sess):
    prompt = (data.get("prompt") or "").strip()
    if not prompt or prompt.startswith("/"):
        return None
    out = {}
    if not sess.get("goal"):
        first = next((l.strip() for l in prompt.splitlines() if l.strip()), "")
        picked, pick_ctx = menu_pick(data, sess, prompt)
        inherited = sess.get("pending_goal")
        if picked:
            goal = picked
        elif inherited and (len(prompt.split()) <= 3 or first.lower().strip(".! ") in CONTINUE_WORDS):
            goal = inherited
        else:
            goal = goal_text(prompt)
        if not goal:
            return None
        sess["goal"] = goal
        sess["prompts"] = 1
        common.save_session(sid, sess)
        out = {
            "additionalContext": (
                "lean-session: session goal = \"{}\". Keep this session to that goal. "
                "If a later request falls outside it, say so briefly and suggest finishing "
                "with a handoff and a fresh session.".format(goal)
            ) + ("\n\n" + pick_ctx if pick_ctx else ""),
            "sessionTitle": goal[:60],
        }
        return out
    sess["prompts"] = sess.get("prompts", 0) + 1
    nudge = sess.pop("nudge", None)
    common.save_session(sid, sess)
    if nudge:
        out = {"additionalContext": "lean-session: " + nudge + " — update its State / next step and "
                                    "TASKS.md Next cell at this checkpoint.",
               "systemMessage": "lean-session: " + nudge}
    n = int(common.option("drift_every_n", 5))
    if n > 0 and sess["prompts"] % n == 0:
        verdict = None if out else common.run_haiku(DRIFT_PROMPT.format(goal=sess["goal"] + (" (next: " + sess["task_next"] + ")" if sess.get("task_next") else ""), prompt=prompt[:2000]), timeout=25)
        if verdict and verdict.upper().startswith("OUT"):
            reason = verdict.split(":", 1)[-1].strip()
            out = {
                "additionalContext": (
                    "lean-session drift check: this request looks outside the session goal "
                    "(\"{}\"): {}. Tell the user in one line before proceeding.".format(sess["goal"], reason)
                ),
                "systemMessage": "lean-session: possible drift from goal — " + reason,
            }
    return out or None


def main():
    data = common.read_input()
    sid = data.get("session_id")
    if not sid:
        return
    with common.locked(sid):
        sess = common.load_session(sid)
        blocked = cold_guard(data, sid, sess)
        out = None if blocked else goal_step(data, sid, sess)
    if blocked:
        sys.exit(2)
    if out:
        msg = out.pop("systemMessage", None)
        payload = {"hookSpecificOutput": dict(hookEventName="UserPromptSubmit", **out)}
        if msg:
            payload["systemMessage"] = msg
        common.emit(payload)


if __name__ == "__main__":
    common.guarded(main)
