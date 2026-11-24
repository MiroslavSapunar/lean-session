"""context_scan on a synthetic home: every check fires once, clean files stay clean."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import context_scan  # noqa: E402


def make(home, cwd):
    (home / ".claude").mkdir(parents=True)
    (home / "real.md").write_text("x")
    (home / "work" / "acme-api" / ".git").mkdir(parents=True)
    (home / ".claude" / "CLAUDE.md").write_text(
        "# Global\n\n- Read `~/real.md` first.\n- Also `~/gone/notes.md` and `<scratchpad>/x.prompt`. Run `/lean-session:delegate`.\n"
        "- @~/missing-import.md\n- Deploy from ~/work/acme-api with make.\n"
        "- Always run the full test suite before every single commit.\n"
        "```\n`~/inside/fence.md`\n```\n")
    cwd.mkdir(parents=True)
    (cwd / "CLAUDE.md").write_text("- always run the full test suite before every single commit!\n")
    mem = home / ".claude" / "projects" / context_scan.claude_slug(cwd) / "memory"
    mem.mkdir(parents=True)
    (mem / "MEMORY.md").write_text("- [A](a.md) — a\n- [Gone](gone.md) — dangling\n")
    (mem / "a.md").write_text("---\nname: a\ndescription: d\nmetadata:\n  type: user\n---\nbody\n")
    (mem / "orphan.md").write_text("no frontmatter\n")


def test_scan_finds_each_problem():
    with tempfile.TemporaryDirectory() as t:
        home, cwd = Path(t) / "home", Path(t) / "home" / "proj"
        make(home, cwd)
        r = context_scan.scan(cwd, home)
        kinds = sorted(f["kind"] for f in r["findings"])
        assert kinds == sorted(["missing-path", "missing-import", "project-in-global", "near-duplicate",
                                "index-dangling", "index-missing", "memory-frontmatter"]), kinds
        details = " ".join(f["detail"] for f in r["findings"])
        assert "~/gone/notes.md" in details and "fence" not in details and "scratchpad" not in details and "delegate" not in details
        assert "~/work/acme-api" in details


def test_size_limits():
    with tempfile.TemporaryDirectory() as t:
        home, cwd = Path(t) / "home", Path(t) / "home" / "proj"
        make(home, cwd)
        (cwd / "CLAUDE.md").write_text("".join("line %d\n" % i for i in range(250)))
        r = context_scan.scan(cwd, home)
        assert any(f["kind"] == "size" and "250 lines" in f["detail"] for f in r["findings"])


def test_review_false_positives_are_gone():
    with tempfile.TemporaryDirectory() as t:
        home, cwd = Path(t) / "home", Path(t) / "home" / "proj"
        make(home, cwd)
        (cwd / "docs").mkdir()
        (cwd / "docs" / "rules.md").write_text("x")
        (cwd / "CLAUDE.md").write_text(
            "Ask @acme/reviewers before merge. Load @docs/rules.md!\n"
            "````markdown\n```python\n`missing/file.md`\n```\n````\n")
        mem = home / ".claude" / "projects" / context_scan.claude_slug(cwd) / "memory"
        (mem / "MEMORY.md").write_text("- [A](a.md#details)\n- [Spec](https://x.test/spec.md)\n- [O](orphan.md)\n")
        (mem / "orphan.md").write_text("---\r\nname: o\r\ndescription: d\r\ntype: user\r\n---\r\n")
        (mem / "bad.md").write_text("---\nfilename: x\nmydescription: y\nfiletype: z\n---\n")
        (mem / "MEMORY.md").write_text((mem / "MEMORY.md").read_text() + "- [B](bad.md)\n")
        r = context_scan.scan(cwd, home)
        proj = [f for f in r["findings"] if not f["file"].endswith(".claude/CLAUDE.md")]
        assert [f["kind"] for f in proj] == ["memory-frontmatter"] and proj[0]["file"].endswith("bad.md"), proj


def test_unreadable_file_is_reported_not_fatal():
    with tempfile.TemporaryDirectory() as t:
        home, cwd = Path(t) / "home", Path(t) / "home" / "proj"
        make(home, cwd)
        (cwd / "CLAUDE.md").chmod(0)
        try:
            r = context_scan.scan(cwd, home)
        finally:
            (cwd / "CLAUDE.md").chmod(0o644)
        assert any(f["kind"] == "read-error" for f in r["findings"]) or os.geteuid() == 0


def test_due_and_mark_reviewed():
    with tempfile.TemporaryDirectory() as st:
        env = dict(os.environ, XDG_STATE_HOME=st)
        script = str(ROOT / "scripts" / "context_scan.py")
        assert subprocess.run([sys.executable, script, "--due"], env=env).returncode == 0
        subprocess.run([sys.executable, script, "--mark-reviewed"], env=env, capture_output=True)
        assert subprocess.run([sys.executable, script, "--due"], env=env).returncode == 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
