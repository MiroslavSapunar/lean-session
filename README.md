# lean-session

Claude Code plugin for token-frugal sessions.

| Feature | Status |
|---|---|
| (d) Cold-cache guard: blocks the first prompt after the prompt cache expired; handoff is written without touching the cold session | M1 |
| (e) One goal per session: first prompt = goal + title; Haiku drift check every N prompts; rolling handoff loaded on `/clear` | M1 |
| (c) Usage gauge: model·effort, context %, cost, cache countdown, 5h / 7d plan limits, Codex 5h / 7d; per-turn cost log | M2 |
| (f) CLAUDE.md / memory review: `/lean-session:context-review`, nudged at startup every N days | M3 |
| (b) Local LLM delegation: delegates detected at startup, `/lean-session:delegate`; add a tool = one `delegates/*.json` | M4 |
| (a) Effort/model routing | planned (needs ~1 week of cost log) |

## Install on a machine (macOS, Ubuntu, WSL — needs `python3`)

```sh
claude plugin marketplace add MiroslavSapunar/lean-session
claude plugin install lean-session@lean-session --scope user
```
Then in a session: `/lean-session:setup` (installs the status line; once per machine).
Update later: `claude plugin marketplace update lean-session`.

## Where things live

- State and handoffs: `${XDG_STATE_HOME:-~/.local/state}/lean-session/` (machine-local, never in repos).
- Latest handoff for a project: `handoffs/<project-path-slug>/latest.md`.
- Per-turn cost log: `costs.jsonl`. Codex limits cache: `codex_limits.json` (refreshed every 10 min via `codex app-server`).
- Options (`/plugin` → lean-session → configure): `drift_every_n` (5, 0 = off), `handoff_max_age_days` (7), `review_every_days` (14, 0 = off).

## Develop

`for t in tests/test_*.py; do python3 $t || break; done`
