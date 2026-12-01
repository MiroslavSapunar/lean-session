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

## Usage

Everything below runs on its own once the plugin is installed; you only act when it asks.

**Start a session.** Your first prompt becomes the session goal and title, so make it a real goal ("Add retry to the upload client"), not "hi". If the last session in this project left a handoff (< 7 days), it is loaded and Claude asks you to confirm its goal or set a new one; answering `continue` keeps it.

**During the session.**
- The status line shows one row per LLM tool:
  ```
  Opus 5.5·medium │ ctx 12% │ $2.44 │ cache 59m │ 5h 8% ↻4h14 │ 7d 6% ↻Sun
  codex │ 5h 9% ↻3h34 │ 7d 1% ↻Tue
  ```
  `cache` counts down to prompt-cache expiry (yellow < 5m); limits turn yellow at 80%, red at 90%; `↻` is time to reset.
- Every 5th prompt is checked against the goal. If it drifts you get a one-line note; nothing is blocked. Off-goal work → finish here, then `/clear` for a new session.
- Bulk, mechanical or long-read work can go to Codex: `/lean-session:delegate`.

**Coming back after a break.** If the prompt cache has expired, your first prompt is blocked once with the rebuild cost, and a handoff is written (summary added by Haiku within ~90s). Then either:
- `/clear` → fresh, cheap session with the handoff loaded (usually the right call), or
- press ↑ and resend → continue the old session and pay the rebuild.

**Ending.** Nothing to do: a handoff is rewritten after every turn. For a deliberate wrap-up with decisions sorted into your notes, use `/save-session` if you have it.

**Every 14 days** a startup line says a CLAUDE.md/memory review is due → `/lean-session:context-review`.

## Skills

| Skill | When to use |
|---|---|
| `/lean-session:setup` | Once per machine after install: installs the status line (backs up an existing one, asks first). |
| `/lean-session:goal [new goal]` | No argument: show the session goal. With one: replace it. If the new goal is unrelated to the work so far, it recommends a fresh session instead. |
| `/lean-session:context-review` | Scan CLAUDE.md files and memory for broken paths/imports, index gaps, duplicates, project facts in the global file and size limits; proposes minimal edits and applies only those you approve. |
| `/lean-session:delegate [task]` | Hand heavy, bounded work to a local CLI (Codex): writes a self-contained brief, runs it in the background, reviews the diff. Shows you the brief first when the task has a trade-off; the delegate never commits. |

Claude also invokes `goal`, `context-review` and `delegate` on its own when the conversation calls for them.

## Add another LLM tool

Drop a `delegates/<name>.json` next to `codex.json` (detect command, version regex, run template, sandbox values). It is then listed at session start and offered by `/lean-session:delegate`. A status-line row also needs a limits reader in `scripts/delegates.py` (`LIMIT_READERS`).

## Where things live

- State and handoffs: `${XDG_STATE_HOME:-~/.local/state}/lean-session/` (machine-local, never in repos).
- Handoffs: `handoffs/<project-path-slug>/task-NNN.md` per task, `adhoc.md` otherwise; `/lean-session:goal done` deletes it.
- Per-turn cost log: `costs.jsonl`. Codex limits cache: `codex_limits.json` (refreshed every 10 min via `codex app-server`).
- Options (`/plugin` → lean-session → configure): `drift_every_n` (5, 0 = off), `handoff_max_age_days` (7), `review_every_days` (14, 0 = off), `neglect_after_days` (5).

## Develop

`for t in tests/test_*.py; do python3 $t || break; done`

Task files (`TASKS.md`, `tasks/`) must lint clean before a commit: `python3 scripts/tasks_lint.py`.
