"""SessionStart: load the previous handoff on startup/clear; warn on a cold resume."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402


def main():
    data = common.read_input()
    sid = data.get("session_id")
    source = data.get("source")
    cwd = data.get("cwd")
    ctx = []
    msg = None

    if source in ("startup", "clear"):
        latest = common.handoff_dir(cwd) / "latest.md"
        max_age = float(common.option("handoff_max_age_days", 7)) * 86400
        text = latest.read_text() if latest.exists() else ""
        fresh = text and time.time() - latest.stat().st_mtime < max_age
        if fresh and not text.startswith("<!-- lean-session:" + str(sid) + " -->"):
            ctx.append(
                "lean-session: handoff from the previous session in this project is below. "
                "Before doing anything, state its goal and next step in one line and ask the user "
                "to confirm or set a new goal for this session.\n\n" + text
            )
            goal = next((l.split("**Goal:**", 1)[1].strip() for l in text.splitlines() if "**Goal:**" in l), "")
            if goal and goal != "(not set)" and sid:
                with common.locked(sid):
                    sess = common.load_session(sid)
                    sess["pending_goal"] = goal
                    common.save_session(sid, sess)
            msg = "lean-session: previous handoff loaded (" + str(latest) + ")"

    elif source == "resume" and data.get("prompt_cache_likely_expired"):
        usd = data.get("estimated_cache_write_usd")
        mins = int((data.get("seconds_since_last_response") or 0) // 60)
        msg = (
            "lean-session: resuming a cold session ({}m idle{}). Consider /clear — the handoff "
            "for this project is loaded on a fresh start.".format(mins, ", ≈${:.2f} to rebuild".format(usd) if usd else "")
        )

    payload = {}
    if ctx:
        payload["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": "\n\n".join(ctx)}
    if msg:
        payload["systemMessage"] = msg
    if payload:
        common.emit(payload)


if __name__ == "__main__":
    common.guarded(main)
