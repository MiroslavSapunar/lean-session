"""tasks_lint: this repo is clean; a synthetic workspace trips each check once."""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import tasks_lint  # noqa: E402

HEAD = "# t tasks\n| # | Task | P | Status | Next (one line) |\n|---|------|---|--------|-----------------|\n"


def ws(t, rows, files, tail="\n## Ideas\n- x: y\n\n## Recently closed\n- 009 old — done\n"):
    d = Path(t)
    (d / "tasks").mkdir()
    (d / "TASKS.md").write_text(HEAD + "".join(r + "\n" for r in rows) + tail)
    for name, hdr in files.items():
        (d / "tasks" / name).write_text("# x\n" + hdr + "\n\n## Goal\n")
    return d


def test_this_repo_is_clean():
    r = tasks_lint.lint(ROOT)
    assert r["errors"] == [], r


def test_parse_sections():
    with tempfile.TemporaryDirectory() as t:
        d = ws(t, ["| 001 | [A](tasks/001_c_a.md) | P1 | active | do it |", "| 002 | bare | P2 | ready | — |"],
               {"001_c_a.md": "status: active · P1 · category: c"})
        p = tasks_lint.parse(d)
        assert [r["num"] for r in p["rows"]] == ["001", "002"]
        assert p["rows"][0]["title"] == "A" and p["rows"][0]["file"] == "tasks/001_c_a.md"
        assert p["rows"][1]["file"] is None and p["rows"][1]["next"] == ""
        assert p["ideas"] == ["x: y"] and p["closed"] == ["009 old — done"]
        assert tasks_lint.lint(d) == {"errors": [], "warnings": []}


def test_each_error_once():
    rows = [
        "| 001 | [A](tasks/001_c_a.md) | P1 | active | ok |",
        "| 001 | dup | P2 | ready | — |",
        "| 02 | short num | P2 | ready | — |",
        "| 003 | nop | P4 | ready | — |",
        "| 004 | bad status | P2 | doing | — |",
        "| 005 | closed here | P2 | done | — |",
        "| 006 | long | P2 | ready | " + "x" * 91 + " |",
        "| 007 | [Missing](tasks/007_c_m.md) | P2 | ready | — |",
        "| 008 | [Wrong](tasks/010_c_w.md) | P2 | ready | — |",
        "| 011 | [Mismatch](tasks/011_c_h.md) | P2 | ready | — |",
        "| 012 | [Closed](tasks/DONE_012_c_d.md) | P2 | ready | — |",
        "| 013 | three | cells |",
    ]
    files = {"001_c_a.md": "status: active · P1 · category: c",
             "010_c_w.md": "status: ready · P2 · category: c",
             "011_c_h.md": "status: blocked(001) · P2 · category: c",
             "DONE_012_c_d.md": "status: done · P2 · category: c",
             "014_c_orphan.md": "status: ready · P2 · category: c"}
    with tempfile.TemporaryDirectory() as t:
        d = ws(t, rows, files)
        errs = tasks_lint.lint(d)["errors"]
        for needle in ["duplicate number", "3 digits", "P1–P3", "unknown status", "closed status",
                       "Next is 91", "linked file missing", "does not match row", "links a closed file",
                       "≠ row", "malformed row", "014_c_orphan.md has no row"]:
            assert sum(needle in e for e in errs) == 1, (needle, errs)
        assert len(errs) == 12, errs


def test_cap_is_warning_and_blocked_counts():
    rows = ["| %03d | t%d | P2 | %s | — |" % (i, i, "blocked(x)" if i == 6 else "ready") for i in range(1, 7)]
    with tempfile.TemporaryDirectory() as t:
        r = tasks_lint.lint(ws(t, rows, {}))
        assert r["errors"] == [] and r["warnings"] == ["6 open tasks (recommended cap 5)"], r


def test_next_number_counts_closed_and_files():
    with tempfile.TemporaryDirectory() as t:
        d = ws(t, ["| 003 | a | P2 | ready | — |"], {"CANCEL_007_c_x.md": "status: cancelled · P2"})
        assert tasks_lint.next_number(d) == "010"  # closed list has 009
        (d / "TASKS.md").unlink()
        assert tasks_lint.next_number(d) == "008"


def test_cli_exit_codes():
    script = str(ROOT / "scripts" / "tasks_lint.py")
    assert subprocess.run([sys.executable, script, "--cwd", str(ROOT)], capture_output=True).returncode == 0
    with tempfile.TemporaryDirectory() as t:
        assert subprocess.run([sys.executable, script, "--cwd", t], capture_output=True).returncode == 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
