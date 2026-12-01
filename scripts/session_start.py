"""SessionStart: task menu (or the previous handoff) on startup/clear; warn on a cold resume."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402
import context_scan  # noqa: E402
import delegates  # noqa: E402
import tasks_lint  # noqa: E402
import tasks_menu  # noqa: E402


def tidy(d, data_tasks):
    """Legacy latest.md → adhoc.md; drop per-sid copies; drop handoffs of closed or missing tasks."""
    if not d.is_dir():
        return
    legacy = d / "latest.md"
    if legacy.is_file() and not (d / "adhoc.md").exists():
        legacy.rename(d / "adhoc.md")
    open_nums = None
    if data_tasks is not None:
        open_nums = {r["num"] for r in data_tasks["rows"] if tasks_lint.is_open(r["status"])}
    for p in d.glob("*.md"):
        if p.name == "adhoc.md":
            continue
        if p.name.startswith("task-"):
            if open_nums is not None and p.stem[5:] not in open_nums:
                p.unlink()
        else:
            p.unlink()


def first_visit(cwd):
    """True the first time a project without TASKS.md is seen (the hint shows once)."""
    path = common.STATE / "tasks_hint.json"
    seen = common._read_json(path)
    slug = common.project_slug(cwd)
    if slug in seen:
        return False
    seen[slug] = int(time.time())
    common._write_json(path, seen)
    return True


def main():
    data = common.read_input()
    sid = data.get("session_id")
    source = data.get("source")
    cwd = data.get("cwd")
    ctx = []
    msg = None

    if source in ("startup", "clear"):
        max_age = float(common.option("handoff_max_age_days", 7)) * 86400
        data_tasks = tasks_lint.parse(cwd) if cwd else None
        tidy(common.handoff_dir(cwd), data_tasks)
        latest = common.handoff_path(cwd)
        text = latest.read_text() if latest.is_file() and latest.stat().st_size < 200_000 else ""
        fresh = text and time.time() - latest.stat().st_mtime < max_age
        fresh = fresh and not text.startswith("<!-- lean-session:" + str(sid) + " -->")
        goal = common.handoff_goal(text)
        menu = tasks_menu.slots(cwd, float(common.option("neglect_after_days", 5))) if cwd else None
        if menu is not None:
            entries, open_n = menu
            adhoc = (goal, latest.stat().st_mtime) if fresh and goal and goal != "(not set)" else None
            ticks = {p.stem[5:] for p in common.handoff_dir(cwd).glob("task-*.md")
                     if time.time() - p.stat().st_mtime < max_age}
            msg = tasks_menu.render(entries, open_n, adhoc, ticks)
            keys = {e["key"]: e["row"]["num"] for e in entries}
            if adhoc:
                keys["c"] = "adhoc"
            if sid:
                with common.locked(sid):
                    sess = common.load_session(sid)
                    sess["menu"] = keys
                    sess["handoff_path"] = str(latest)
                    common.save_session(sid, sess)
            ctx.append(msg + "\n\nThe user already sees this menu; don't repeat it. A first reply of one "
                       "key is mapped to its task by the hook.\n\n" + tasks_menu.RULES)
        elif fresh:
            ctx.append(
                "lean-session: handoff from the previous session in this project is below. "
                "Before doing anything, state its goal and next step in one line and ask the user "
                "to confirm or set a new goal for this session.\n\n" + text
            )
            if goal and goal != "(not set)" and sid:
                with common.locked(sid):
                    sess = common.load_session(sid)
                    sess["pending_goal"] = goal
                    common.save_session(sid, sess)
            msg = "lean-session: previous handoff loaded (" + str(latest) + ")"

    if source in ("startup", "clear"):
        line = delegates.summary_line()
        if line:
            ctx.append(line)

    if source == "resume" and data.get("prompt_cache_likely_expired"):
        usd = data.get("estimated_cache_write_usd")
        mins = int((data.get("seconds_since_last_response") or 0) // 60)
        msg = (
            "lean-session: resuming a cold session ({}m idle{}). Consider /clear — the handoff "
            "for this project is loaded on a fresh start.".format(mins, ", ≈${:.2f} to rebuild".format(usd) if usd else "")
        )

    notes = [msg] if msg else []
    if source == "startup" and context_scan.due(float(common.option("review_every_days", 14))):
        notes.append("lean-session: review due → /lean-session:context-review"
                     + (" + /lean-session:tasks sweep" if cwd and (Path(cwd) / "TASKS.md").is_file() else ""))
    if source == "startup" and cwd and not (Path(cwd) / "TASKS.md").is_file() and first_visit(cwd):
        notes.append("lean-session: no TASKS.md here — /lean-session:tasks add to start one")
    msg = "\n".join(notes) or None

    payload = {}
    if ctx:
        payload["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": "\n\n".join(ctx)}
    if msg:
        payload["systemMessage"] = msg
    if payload:
        common.emit(payload)


if __name__ == "__main__":
    common.guarded(main)
