"""(f) Mechanical checks of CLAUDE.md files and auto-memory → JSON on stdout.

  python3 context_scan.py [--cwd DIR] [--home DIR]   scan
  python3 context_scan.py --mark-reviewed            record today's review
  python3 context_scan.py --due                      exit 0 if a review is due

The context-review skill reads this output and proposes the edits; nothing here
changes a reviewed file.
"""
import difflib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402

REVIEW = common.STATE / "review.json"
CLAUDE_MD_MAX_LINES = 200
MEMORY_MAX_LINES = 200
MEMORY_MAX_BYTES = 25 * 1024
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
CODE_SPAN = re.compile(r"`([^`\n]+)`")
# @import: explicit path prefix, or a bare path with a file extension (not @org/team)
IMPORT = re.compile(r"(?:^|\s)@((?:~|\.{1,2})?/[^\s`)]+|[\w./-]*\.[A-Za-z0-9]{1,6}\b)")
INDEX_LINK = re.compile(r"(?<!!)\]\(([^)\s#?]+\.md)(?:[#?][^)]*)?\)")
MAX_DUP_LINES = 2000
PLACEHOLDER = re.compile(r"[<>${}*|]|\.\.\.|…")


def claude_slug(path):
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(path))


def targets(cwd, home):
    """(label, path) of every instruction/memory file that loads for cwd."""
    out = [("global", home / ".claude" / "CLAUDE.md")]
    for d in [cwd] + list(cwd.parents):
        if d == home or d == d.parent:
            break
        for name in ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md"):
            out.append(("project", d / name))
    mem = home / ".claude" / "projects" / claude_slug(cwd) / "memory"
    if mem.is_dir():
        out += [("memory-index", mem / "MEMORY.md")] + [
            ("memory", p) for p in sorted(mem.glob("*.md")) if p.name != "MEMORY.md"]
    return [(k, p) for k, p in out if p.is_file()], mem  # is_file: no FIFOs/devices


def prose_lines(text):
    """(lineno, line) outside fenced code blocks; a fence closes only on the same
    character with at least the opening length."""
    fence = None
    for i, line in enumerate(text.splitlines(), 1):
        m = FENCE.match(line)
        if m:
            mark = m.group(1)
            if fence is None:
                fence = mark
                continue
            if mark[0] == fence[0] and len(mark) >= len(fence) and not line.strip()[len(mark):].strip():
                fence = None
                continue
        if fence is None:
            yield i, line


def clean_ref(s):
    return s.strip().rstrip(".,:;!?'\")")


def looks_like_path(s):
    s = s.strip()
    s = clean_ref(s)
    if " " in s or PLACEHOLDER.search(s) or "://" in s or s.startswith("-"):
        return False
    if s.startswith("/") and s.count("/") == 1:  # /command or /plugin:skill, not a path
        return False
    if s.startswith(("~/", "/", "./", "../")):
        return len(s) > 2
    return "/" in s and bool(re.search(r"\.[A-Za-z0-9]{1,6}$", s))


def resolve(s, base, cwd, home):
    s = clean_ref(s)
    if s.startswith("~/"):
        return [home / s[2:]]
    if s.startswith("/"):
        return [Path(s)]
    return [base / s, cwd / s, home / s]


def git_root(p, home):
    """Nearest ancestor (below home) holding .git, else None."""
    p = Path(clean_ref(str(p)))
    for d in [p] + list(p.parents):
        if d == home or d == d.parent:
            return None
        if (d / ".git").exists():
            return str(d).replace(str(home), "~", 1)
    return None


def frontmatter_keys(text):
    """Keys (any nesting depth) of a leading --- block, or None if there is none."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    keys = set()
    for line in lines[1:]:
        if line.strip() == "---":
            return keys
        m = re.match(r"^\s*([A-Za-z_][\w-]*):", line)
        if m:
            keys.add(m.group(1))
    return None


def scan(cwd, home):
    cwd, home = Path(os.path.abspath(cwd)), Path(os.path.abspath(home))
    files, mem_dir = targets(cwd, home)
    report = {"cwd": str(cwd), "memory_dir": str(mem_dir), "files": [], "findings": []}

    def find(kind, path, line, text, detail=""):
        report["findings"].append({"kind": kind, "file": str(path), "line": line,
                                   "text": text.strip()[:200], "detail": detail})

    texts = {}
    for label, path in files:
        try:
            text = path.read_text(errors="replace")
        except OSError as e:
            find("read-error", path, 0, "", str(e))
            continue
        texts[path] = (label, text)
        n_lines, n_bytes = len(text.splitlines()), len(text.encode())
        report["files"].append({"path": str(path), "kind": label, "lines": n_lines, "bytes": n_bytes})
        if label in ("global", "project") and n_lines > CLAUDE_MD_MAX_LINES:
            find("size", path, 0, "", "{} lines; keep CLAUDE.md under {}".format(n_lines, CLAUDE_MD_MAX_LINES))
        if label == "memory-index" and (n_lines > MEMORY_MAX_LINES or n_bytes > MEMORY_MAX_BYTES):
            find("size", path, 0, "", "{} lines / {} bytes; only the first {} lines or {}KB load".format(
                n_lines, n_bytes, MEMORY_MAX_LINES, MEMORY_MAX_BYTES // 1024))

        for i, line in prose_lines(text):
            for m in IMPORT.finditer(CODE_SPAN.sub("", line)):
                ref = m.group(1)
                if not any(p.exists() for p in resolve(ref, path.parent, cwd, home)):
                    find("missing-import", path, i, line, "@" + ref + " does not exist")
            for m in CODE_SPAN.finditer(line):
                ref = m.group(1)
                if looks_like_path(ref) and not any(p.exists() for p in resolve(ref, path.parent, cwd, home)):
                    find("missing-path", path, i, line, ref + " not found")
            if label == "global":
                for ref in set(re.findall(r"(?:~|" + re.escape(str(home)) + r")/[^\s`'\")]+", line)):
                    repo = git_root(resolve(ref, path.parent, cwd, home)[0], home)
                    if repo:
                        find("project-in-global", path, i, line,
                             "{} is inside the repo {}; may belong in that project's CLAUDE.md".format(ref, repo))

        if label == "memory":
            keys = frontmatter_keys(text) or set()
            missing = [k for k in ("name", "description", "type") if k not in keys]
            if missing:
                find("memory-frontmatter", path, 1, "", "missing " + ", ".join(missing))

    index = next((p for p, (k, _) in texts.items() if k == "memory-index"), None)
    if mem_dir.is_dir():
        linked = set()
        if index:
            for i, line in enumerate(texts[index][1].splitlines(), 1):
                for ref in INDEX_LINK.findall(line):
                    if "://" in ref:
                        continue
                    linked.add(Path(ref).name)
                    if not (mem_dir / ref).exists():
                        find("index-dangling", index, i, line, ref + " does not exist")
        if not index:
            find("index-absent", mem_dir / "MEMORY.md", 0, "", "memory files exist but MEMORY.md does not")
        else:
            for p, (k, _) in texts.items():
                if k == "memory" and p.name not in linked:
                    find("index-missing", p, 0, "", "not listed in MEMORY.md")

    norm = []
    for p, (_, text) in texts.items():
        for i, line in prose_lines(text):
            words = re.sub(r"[^\w\s]", " ", line.lower()).split()
            if len(words) >= 6:
                norm.append((p, i, line, " ".join(words)))
    if len(norm) > MAX_DUP_LINES:
        find("size", mem_dir, 0, "", "{} prose lines; near-duplicate check skipped".format(len(norm)))
        norm = []
    for a in range(len(norm)):
        for b in range(a + 1, len(norm)):
            pa, ia, la, na = norm[a]
            pb, ib, lb, nb = norm[b]
            sm = difflib.SequenceMatcher(None, na, nb)
            if sm.real_quick_ratio() >= 0.85 and sm.quick_ratio() >= 0.85 and sm.ratio() >= 0.85:
                find("near-duplicate", pa, ia, la, "≈ {}:{}".format(pb, ib))

    last = common._num(common._read_json(REVIEW).get("ts"))
    report["last_review_days"] = round((time.time() - last) / 86400, 1) if last else None
    return report


def due(days):
    last = common._num(common._read_json(REVIEW).get("ts"))
    return days > 0 and (not last or time.time() - last > days * 86400)


def main():
    args = sys.argv[1:]
    if "--mark-reviewed" in args:
        common._write_json(REVIEW, {"ts": time.time()})
        print("review recorded")
        return
    if "--due" in args:
        sys.exit(0 if due(float(common.option("review_every_days", 14))) else 1)
    get = lambda flag, default: args[args.index(flag) + 1] if flag in args else default  # noqa: E731
    print(json.dumps(scan(get("--cwd", os.getcwd()), get("--home", str(Path.home()))), indent=1))


if __name__ == "__main__":
    main()
