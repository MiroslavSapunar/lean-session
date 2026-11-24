"""Install the lean-session status line on this machine.

  python3 setup.py --check   show current statusLine, change nothing
  python3 setup.py           back up current statusLine, install ours

The statusLine points at a stable launcher (plugin install paths change with
each version), which resolves the current install from installed_plugins.json.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402

SETTINGS = Path.home() / ".claude" / "settings.json"
LAUNCHER = common.STATE / "statusline_launcher.py"
BACKUP = common.STATE / "statusline.backup.json"

LAUNCHER_SRC = '''import json, os, runpy, sys
from pathlib import Path
reg = Path.home() / ".claude" / "plugins" / "installed_plugins.json"
try:
    entries = json.loads(reg.read_text())["plugins"]["lean-session@lean-session"]
    root = Path(entries[0]["installPath"])
except Exception:
    print("lean-session: plugin not installed"); sys.exit(0)
sys.argv = [str(root / "scripts" / "statusline.py")]
runpy.run_path(sys.argv[0], run_name="__main__")
'''


def main():
    settings = json.loads(SETTINGS.read_text()) if SETTINGS.exists() else {}
    current = settings.get("statusLine")
    wanted = {"type": "command", "command": 'python3 "{}"'.format(LAUNCHER), "refreshInterval": 30}
    if "--check" in sys.argv:
        print("current statusLine:", json.dumps(current))
        print("would install:     ", json.dumps(wanted))
        return
    LAUNCHER.parent.mkdir(parents=True, exist_ok=True)
    LAUNCHER.write_text(LAUNCHER_SRC)
    if current and current != wanted:
        BACKUP.write_text(json.dumps(current, indent=1))
        print("backed up previous statusLine to", BACKUP)
    settings["statusLine"] = wanted
    SETTINGS.write_text(json.dumps(settings, indent=2) + "\n")
    print("installed statusLine →", LAUNCHER)


if __name__ == "__main__":
    common.guarded(main)
