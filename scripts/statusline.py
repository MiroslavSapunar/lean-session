"""Status line: one-line gauge + persist cache/rate-limit state for the hooks.

Install with /lean-session:setup (a plugin cannot ship a statusLine itself).
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402
import delegates  # noqa: E402

DIM, RED, YEL, RST = "\033[2m", "\033[31m", "\033[33m", "\033[0m"


def _pct(label, win):
    if not win or win.get("used_percentage") is None:
        return None
    p = float(win["used_percentage"])
    reset = common.to_epoch(win.get("resets_at"))
    when = ""
    if reset:
        left = reset - time.time()
        when = " ↻" + (f"{int(left // 3600)}h{int(left % 3600 // 60):02d}" if left < 86400
                       else datetime.fromtimestamp(reset).strftime("%a"))
    color = RED if p >= 90 else YEL if p >= 80 else ""
    return f"{color}{label} {p:.0f}%{when}{RST if color else ''}"


def render(d):
    parts = []
    model = (d.get("model") or {}).get("display_name") or "?"
    effort = (d.get("effort") or {}).get("level")
    parts.append(model + ("·" + effort if effort else ""))
    cw = d.get("context_window") or {}
    if cw.get("used_percentage") is not None:
        parts.append(f"ctx {float(cw['used_percentage']):.0f}%")
    cost = (d.get("cost") or {}).get("total_cost_usd")
    if cost is not None:
        parts.append(f"${cost:.2f}")
    pc = d.get("prompt_cache") or {}
    exp = common.to_epoch(pc.get("expires_at"))
    if exp:
        left = exp - time.time()
        if left <= 0:
            parts.append(f"{RED}cache cold{RST}")
        else:
            txt = f"cache {int(left // 60)}m"
            parts.append(f"{YEL}{txt}{RST}" if left < 300 else txt)
    rl = d.get("rate_limits") or {}
    for label, key in (("5h", "five_hour"), ("7d", "seven_day")):
        s = _pct(label, rl.get(key))
        if s:
            parts.append(s)
    sep = f" {DIM}│{RST} "
    lines = [sep.join(parts)]
    for d in delegates.available():  # one row per local LLM tool with a limits reader
        win = delegates.limits(d["name"])
        segs = [s for s in (_pct(k, win.get(k)) for k in sorted(win, key=lambda k: (k != "5h", k))) if s]
        if segs:
            lines.append(sep.join([d["name"]] + segs))
    return "\n".join(lines)


def main():
    try:
        d = json.load(sys.stdin)
        assert isinstance(d, dict)
    except Exception:
        print("lean-session: no data")
        return
    sid = d.get("session_id")
    if sid:
        prev = common.load_status(sid)
        new = {k: d.get(k) for k in ("model", "effort", "prompt_cache", "rate_limits", "context_window", "cost")}
        common.save_status(sid, {k: (v if v is not None else prev.get(k)) for k, v in new.items()})
    try:
        print(render(d))
    except Exception:
        print(str((d.get("model") or {}).get("display_name") or "lean-session"))


if __name__ == "__main__":
    common.guarded(main)
