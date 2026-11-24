# lean-session

Claude Code plugin for token-frugal sessions.

| Feature | Status |
|---|---|
| (d) Cold-cache guard: blocks the first prompt after the prompt cache expired; handoff is written without touching the cold session | M1 |
| (e) One goal per session: first prompt = goal + title; Haiku drift check every N prompts; rolling handoff loaded on `/clear` | M1 |
| (c) Usage gauge: model·effort, context %, cost, cache countdown, 5h / 7d plan limits | M1 basic, M2 |
| (f) CLAUDE.md / memory review · (b) local LLM delegation · (a) effort/model routing | planned |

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
- Options (`/plugin` → lean-session → configure): `drift_every_n` (5, 0 = off), `handoff_max_age_days` (7).

## Develop

`python3 tests/test_transcript.py && python3 tests/test_hooks.py`
