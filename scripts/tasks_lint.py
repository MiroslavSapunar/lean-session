"""Task workflow format: parse TASKS.md + tasks/NNN_*.md, and lint them.

  python3 tasks_lint.py [--cwd DIR] [--json]    lint; exit 1 if any error
  python3 tasks_lint.py --next [--cwd DIR]      print the next free task number

Status and priority live in the TASKS.md row only. Open task files follow templates/task.md
(title line, category line, required sections in order). Errors must be 0 before a commit;
warnings (cap, Ideas line format) are advice only.
"""
import json
import re
import sys
from pathlib import Path

WIP_CAP = 5
NEXT_MAX = 90
OPEN_STATUSES = ("ready", "active", "waiting-user")
CLOSED_STATUSES = ("done", "cancelled", "consolidated")
CLOSED_PREFIXES = ("DONE_", "CANCEL_", "CONSOLIDATE_")
ROW = re.compile(r"^\|\s*(\d+)\s*\|(.*)\|\s*$")
LINK = re.compile(r"^\[([^\]]+)\]\(([^)\s]+)\)$")
FILE_NUM = re.compile(r"^(?:DONE_|CANCEL_|CONSOLIDATE_)?(\d{3})_")
SECTIONS = ("Goal", "Context", "Decisions", "Plan", "Acceptance", "State / next step", "Spin-offs")
IDEA = re.compile(r"^[\w/-]+: \S")


def valid_status(s):
    return s in OPEN_STATUSES or s in CLOSED_STATUSES or bool(re.fullmatch(r"blocked\([^)]+\)", s))


def is_open(s):
    return s not in CLOSED_STATUSES


def parse(cwd):
    """TASKS.md → {"rows": [...], "ideas": [...], "closed": [...], "bad": [(line, text)]}, or None."""
    path = Path(cwd) / "TASKS.md"
    if not path.is_file():
        return None
    out = {"rows": [], "ideas": [], "closed": [], "bad": []}
    section = "rows"
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if line.startswith("## "):
            head = line[3:].strip().lower()
            section = "ideas" if head.startswith("idea") else "closed" if "closed" in head else "other"
            continue
        if section == "rows" and line.startswith("|"):
            m = ROW.match(line)
            if not m:
                if not re.match(r"^\|\s*(#|-)", line):
                    out["bad"].append((n, line))
                continue
            cells = [c.strip() for c in m.group(2).split("|")]
            if len(cells) != 4:
                out["bad"].append((n, line))
                continue
            task, p, status, nxt = cells
            link = LINK.match(task)
            out["rows"].append({
                "num": m.group(1), "title": link.group(1) if link else task,
                "file": link.group(2) if link else None, "p": p, "status": status,
                "next": "" if nxt in ("—", "-") else nxt, "line": n})
        elif section in ("ideas", "closed") and line.startswith("- "):
            out[section].append(line[2:].strip())
    return out


def task_files(cwd):
    d = Path(cwd) / "tasks"
    return sorted(p for p in d.glob("*.md") if FILE_NUM.match(p.name)) if d.is_dir() else []


def next_number(cwd):
    nums = [int(FILE_NUM.match(p.name).group(1)) for p in task_files(cwd)]
    data = parse(cwd) or {"rows": [], "closed": []}
    nums += [int(r["num"]) for r in data["rows"]]
    nums += [int(m.group(1)) for c in data["closed"] if (m := re.match(r"(\d+)\b", c))]
    return "%03d" % (max(nums, default=0) + 1)


def file_shape(f, num):
    """Open task file vs templates/task.md → list of problems (title, category, sections in order)."""
    lines = f.read_text().splitlines()
    out = []
    if not lines or not re.match(r"^# \S+#%s — \S" % num, lines[0]):
        out.append("first line must be '# <project>#%s — <title>'" % num)
    if len(lines) < 2 or not re.match(r"^category: \S+( · Depends: \S.*)?$", lines[1]):
        out.append("second line must be 'category: <c>' (+ ' · Depends: <NNN>')")
    heads = [l[3:].strip() for l in lines if l.startswith("## ")]
    missing = [s for s in SECTIONS if s not in heads]
    if missing:
        out.append("missing sections: " + ", ".join(missing))
    elif [h for h in heads if h in SECTIONS] != list(SECTIONS):
        out.append("sections out of order (want: " + ", ".join(SECTIONS) + ")")
    return out


def lint(cwd):
    """→ {"errors": [str], "warnings": [str]}; no TASKS.md → one error."""
    cwd = Path(cwd)
    data = parse(cwd)
    errors, warnings = [], []
    if data is None:
        return {"errors": ["no TASKS.md"], "warnings": []}
    for n, text in data["bad"]:
        errors.append("TASKS.md:%d malformed row: %s" % (n, text[:60]))
    seen, linked = {}, set()
    for r in data["rows"]:
        where = "TASKS.md:%d %s" % (r["line"], r["num"])
        if not re.fullmatch(r"\d{3}", r["num"]):
            errors.append(where + " number must be 3 digits")
        if r["num"] in seen:
            errors.append(where + " duplicate number (also line %d)" % seen[r["num"]])
        seen[r["num"]] = r["line"]
        if r["p"] not in ("P1", "P2", "P3"):
            errors.append(where + " priority must be P1–P3, got %r" % r["p"])
        if not valid_status(r["status"]):
            errors.append(where + " unknown status %r" % r["status"])
        elif not is_open(r["status"]):
            errors.append(where + " closed status in open table — move to Recently closed")
        if len(r["next"]) > NEXT_MAX:
            errors.append(where + " Next is %d chars (max %d)" % (len(r["next"]), NEXT_MAX))
        if r["file"]:
            f = (cwd / r["file"]).resolve()
            linked.add(f)
            m = FILE_NUM.match(f.name)
            if not f.is_file():
                errors.append(where + " linked file missing: " + r["file"])
            elif not m or m.group(1) != r["num"]:
                errors.append(where + " file number does not match row: " + r["file"])
            elif f.name.startswith(CLOSED_PREFIXES):
                errors.append(where + " open row links a closed file: " + r["file"])
            else:
                errors += ["%s %s" % (r["file"], e) for e in file_shape(f, r["num"])]
    for f in task_files(cwd):
        if not f.name.startswith(CLOSED_PREFIXES) and f.resolve() not in linked:
            errors.append("tasks/%s has no row in TASKS.md" % f.name)
    for idea in data["ideas"]:
        if not IDEA.match(idea):
            warnings.append("Ideas line not '<category>: <idea>': " + idea[:50])
    open_n = sum(1 for r in data["rows"] if is_open(r["status"]))
    if open_n > WIP_CAP:
        warnings.append("%d open tasks (recommended cap %d)" % (open_n, WIP_CAP))
    return {"errors": errors, "warnings": warnings}


def main(argv):
    cwd = Path(argv[argv.index("--cwd") + 1]) if "--cwd" in argv else Path.cwd()
    if "--next" in argv:
        print(next_number(cwd))
        return 0
    r = lint(cwd)
    if "--json" in argv:
        print(json.dumps(r))
    else:
        for e in r["errors"]:
            print("error:", e)
        for w in r["warnings"]:
            print("warning:", w)
        print("%d errors, %d warnings" % (len(r["errors"]), len(r["warnings"])))
    return 1 if r["errors"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
