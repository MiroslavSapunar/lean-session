"""Session-start task menu: staleness from git (or mtime) + slot selection.

Last touched = newest of the task's TASKS.md row (git blame) and its task file
(git log). Uncommitted edits count as now. Outside git: task file mtime only.
"""
import re
import subprocess
import time
from pathlib import Path

import json
import sys

import tasks_lint

GIT_TIMEOUT = 3
RULES = (
    "lean-session task rules:\n"
    "- A spin-off or new sub-goal → one line under TASKS.md Ideas, never a task file. "
    "It becomes a task only when picked from the menu or promoted by the user.\n"
    "- Creating a task with 5+ open → mention the recommended cap once and suggest a demotion; don't block.\n"
    "- A decision → the task file's Decisions, when it is made. At each checkpoint (commit, gate, end of a "
    "plan step) → overwrite the task's State / next step and its TASKS.md Next cell (≤ 90 chars). "
    "Set the row's status to active at the first checkpoint.\n"
    "- One task = one actionable change; investigate/apply/test are plan steps, not tasks.\n"
    "- New task files and TASKS.md follow the templates in " + str(Path(__file__).resolve().parent.parent / "templates")
    + " (shape and section meaning; lint checks it).\n"
    "- Status and priority live only in the TASKS.md row. Before committing task files run: "
    "python3 " + str(Path(__file__).resolve().with_name("tasks_lint.py")) + " --cwd <project root>"
)


def _git(cwd, *args):
    try:
        r = subprocess.run(["git", "-C", str(cwd)] + list(args), capture_output=True, text=True,
                           timeout=GIT_TIMEOUT)
        return r.stdout if r.returncode == 0 else None
    except Exception:
        return None


def touched(cwd, rows):
    """{num: epoch or None} for each row."""
    cwd = Path(cwd)
    now = time.time()
    out = {r["num"]: None for r in rows}
    if _git(cwd, "rev-parse", "--is-inside-work-tree") is None:
        for r in rows:
            f = cwd / r["file"] if r["file"] else None
            if f and f.is_file():
                out[r["num"]] = f.stat().st_mtime
        return out
    line_time = {}
    blame = _git(cwd, "blame", "--line-porcelain", "--", "TASKS.md")
    if blame is None:  # untracked or not committed yet
        line_time = {r["line"]: now for r in rows}
    else:
        sha, n, cur = None, 0, {}
        for l in blame.splitlines():
            m = re.match(r"^([0-9a-f]{40}) \d+ (\d+)", l)
            if m:
                sha, n = m.group(1), int(m.group(2))
            elif l.startswith("committer-time "):
                cur[sha] = int(l.split()[1])
            elif l.startswith("\t"):
                line_time[n] = now if set(sha) == {"0"} else cur.get(sha)
    dirty = set()
    for l in (_git(cwd, "status", "--porcelain", "--", "tasks", "TASKS.md") or "").splitlines():
        dirty.add(l[3:].strip().strip('"').split(" -> ")[-1])
    files = {}
    log = _git(cwd, "log", "--format=@%ct", "--name-only", "--", "tasks") or ""
    t = None
    for l in log.splitlines():
        if l.startswith("@"):
            t = int(l[1:])
        elif l.strip() and l.strip() not in files:
            files[l.strip()] = t
    for r in rows:
        cands = [line_time.get(r["line"])]
        if r["file"]:
            rel = str(Path(r["file"]).as_posix()).lstrip("./")
            cands.append(now if rel in dirty else files.get(rel))
        cands = [c for c in cands if c]
        out[r["num"]] = max(cands) if cands else None
    return out


def slots(cwd, neglect_days=5):
    """→ (entries, open_count) with entries [{key, row, touched, neglected}], or None without TASKS.md."""
    data = tasks_lint.parse(cwd)
    if data is None:
        return None
    rows = [r for r in data["rows"] if tasks_lint.is_open(r["status"])]
    when = touched(cwd, rows)
    pickable = [r for r in rows if r["status"] in ("ready", "active")]
    ranked = sorted(pickable, key=lambda r: (r["p"], r["status"] != "active", -(when[r["num"]] or 0)))
    chosen = ranked[:2]
    rest = [r for r in ranked[2:] if when[r["num"]]]
    entries = [{"row": r, "touched": when[r["num"]], "neglected": False} for r in chosen]
    if rest:
        oldest = min(rest, key=lambda r: when[r["num"]])
        if time.time() - when[oldest["num"]] >= neglect_days * 86400:
            entries.append({"row": oldest, "touched": when[oldest["num"]], "neglected": True})
    if len(entries) < 3 and len(ranked) > 2:
        entries.append({"row": ranked[2], "touched": when[ranked[2]["num"]], "neglected": False})
    for i, e in enumerate(entries, 1):
        e["key"] = str(i)
    return entries, len(rows)


def age(seconds):
    d = int(seconds // 86400)
    if d:
        return "%dd" % d
    h = int(seconds // 3600)
    return "%dh" % h if h else "%dm" % max(1, int(seconds // 60))


def clip(text, n):
    return text if len(text) <= n else text[:n - 1].rsplit(" ", 1)[0] + "…"


def render(entries, open_count, adhoc=None, fresh=()):
    """adhoc = (goal, mtime) of a fresh ad-hoc handoff; fresh = task numbers with a fresh handoff."""
    lines = ["lean-session tasks — reply with a key:"]
    if adhoc:
        lines.append("c   continue: %s  (ad-hoc handoff, %s ago)" % (clip(adhoc[0], 60), age(time.time() - adhoc[1])))
    for e in entries:
        r = e["row"]
        mark = "↺" if r["num"] in fresh else " "
        parts = ["%s %s %s %s" % (e["key"], mark, r["num"], r["title"]), r["p"]]
        if e["neglected"]:
            parts.append("untouched %s" % age(time.time() - e["touched"]))
        elif r["next"]:
            parts.append(clip(r["next"], 50))
        line = " · ".join(parts)
        lines.append(line + ("   ← neglected" if e["neglected"] else ""))
    lines.append("    or type a new goal")
    if open_count > tasks_lint.WIP_CAP:
        lines.append("note: %d open tasks (recommended cap %d)" % (open_count, tasks_lint.WIP_CAP))
    return "\n".join(lines)


def state_section(path):
    """Text of a task file's '## State / next step' section, or ''."""
    try:
        text = Path(path).read_text()
    except Exception:
        return ""
    m = re.search(r"^## State[^\n]*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    return m.group(1).strip() if m else ""


def snapshot(cwd, num):
    """What the Stop nudge compares: the row's Next cell, the file's State section, git HEAD."""
    row = next((r for r in (tasks_lint.parse(cwd) or {}).get("rows", []) if r["num"] == num), None)
    if not row:
        return None
    return {"next": row["next"],
            "state": state_section(Path(cwd) / row["file"]) if row["file"] else "",
            "head": (_git(cwd, "rev-parse", "HEAD") or "").strip()}


def link(sess, cwd, num):
    """Bind a session to task num → goal text, or None if the task is not an open row."""
    row = next((r for r in (tasks_lint.parse(cwd) or {}).get("rows", [])
                if r["num"] == num and tasks_lint.is_open(r["status"])), None)
    if not row:
        return None
    sess["task"] = row["num"]
    sess["task_next"] = row["next"]
    sess["task_base"] = snapshot(cwd, num)
    return "{}#{} — {}".format(Path(cwd).name or "task", row["num"], row["title"]), row


def needs_nudge(sess, cwd, files_touched):
    """True once: a task session that committed or edited files left the task's state untouched."""
    base = sess.get("task_base")
    if not sess.get("task") or sess.get("nudged") or not isinstance(base, dict):
        return False
    now = snapshot(cwd, sess["task"])
    if now is None:
        return False
    worked = bool(files_touched) or (now["head"] and now["head"] != base.get("head"))
    return worked and now["next"] == base.get("next") and now["state"] == base.get("state")


def main(argv):
    cwd = Path(argv[argv.index("--cwd") + 1]) if "--cwd" in argv else Path.cwd()
    r = slots(cwd, float(argv[argv.index("--neglect") + 1]) if "--neglect" in argv else 5)
    if r is None:
        print(json.dumps(None))
        return
    entries, open_n = r
    print(json.dumps({"open": open_n, "slots": [dict(e["row"], key=e["key"], neglected=e["neglected"])
                                                 for e in entries]}))


if __name__ == "__main__":
    main(sys.argv[1:])
