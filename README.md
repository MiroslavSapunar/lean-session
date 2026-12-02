# lean-session

Claude Code plugin for token-frugal sessions.

| Feature | Status |
|---|---|
| (d) Cold-cache guard: blocks the first prompt after the prompt cache expired; handoff is written without touching the cold session | M1 |
| (e) One goal per session: first prompt = goal + title; Haiku drift check every N prompts; rolling handoff loaded on `/clear` | M1 |
| (c) Usage gauge: model·effort, context %, cost, cache countdown, 5h / 7d plan limits, Codex 5h / 7d; per-turn cost log | M2 |
| (f) CLAUDE.md / memory review: `/lean-session:context-review`, nudged at startup every N days | M3 |
| (b) Local LLM delegation: delegates detected at startup, `/lean-session:delegate`; add a tool = one `delegates/*.json` | M4 |
| (g) Task workflow: `TASKS.md` + task files per project, session-start menu (priority + neglected), task-keyed handoffs, `/lean-session:tasks` | M5 |
| (a) Effort/model routing | planned (needs ~1 week of cost log) |

## Install on a machine (macOS, Ubuntu, WSL — needs `python3`)

```sh
claude plugin marketplace add MiroslavSapunar/lean-session
claude plugin install lean-session@lean-session --scope user
```
Then in a session: `/lean-session:setup` (installs the status line; once per machine).
Update later: `claude plugin marketplace update lean-session && claude plugin update lean-session@lean-session`, then restart.

## Usage

Contents: the loop · tasks · a session · coming back · ending · commands.

### The loop

1. **Pick** what to work on from the session-start menu (or type a new goal).
2. **Work** — decisions go into the task file when they're made; at each checkpoint (commit, gate, end of a plan step) Claude rewrites the task's *State / next step* and its `TASKS.md` Next cell.
3. **Hand off** — a handoff is rewritten after every turn, keyed to the task, so `/clear` or a new session continues where you stopped.
4. **Close** — `/lean-session:tasks close NNN done` (or `/lean-session:goal done` for a goal without a task). Either removes the handoff.

### Tasks (per project, in git, never synced between machines)

```markdown
# <project> tasks
| # | Task | P | Status | Next (one line) |
|---|------|---|--------|-----------------|
| 014 | [Samnite War](tasks/014_script_samnite-war.md) | P1 | active | wire the war trigger (step 3) |
| 015 | tooltip font size | P2 | ready | — |

## Ideas
- ui: compact density mode (from 014)

## Recently closed
- 013 log review script — done
```
- `TASKS.md` is the list; all detail lives in `tasks/NNN_<category>_<slug>.md` (Goal, Context, Decisions, Plan, Acceptance, State / next step, Spin-offs). Status and priority live only in the row.
- Priority `P1`–`P3`; no manual ordering — staleness comes from git (or file mtime outside git).
- Status: `ready`, `active`, `waiting-user`, `blocked(<ref>)`. Closed tasks move to `DONE_`/`CANCEL_`/`CONSOLIDATE_` files and the Recently closed list.
- A spin-off is one Ideas line, never a new task, until you pick or promote it.
- Recommended cap: 5 open tasks. Over it you get a note, nothing is blocked.
- New project: `/lean-session:tasks add <title>` creates `TASKS.md`. A project without one shows a one-time hint and otherwise works as before (first prompt = goal).

### Starting a session

With a `TASKS.md`, startup and `/clear` show a menu:
```
lean-session tasks — reply with a key:
c   continue: fix statusline cache colour  (ad-hoc handoff, 2h ago)
1 ↺ 014 Samnite War · P1 · wire the war trigger
2   017 UI tooltips · P1
3   009 log parser · P3 · untouched 41d   ← neglected
    or type a new goal
```
- `1`–`3`: open tasks by priority, `active` before `ready`, most recently touched first. Slot 3 resurfaces the least recently touched task once it's untouched ≥ 5 days, otherwise it's the next by priority. Blocked/waiting tasks are left out.
- `↺`: that task has a handoff from an earlier session; picking it loads the handoff plus the task's State.
- `c`: continue the last session that wasn't on a task.
- Anything else becomes the session goal. If it matches a task, Claude says so and offers `/lean-session:goal task NNN` to link the session to it.

Your reply sets the session goal and title (`<project>#014 — Samnite War`).

### During a session

- The status line shows one row per LLM tool:
  ```
  Opus 5.5·medium │ ctx 12% │ $2.44 │ cache 59m │ 5h 8% ↻4h14 │ 7d 6% ↻Sun
  codex │ 5h 9% ↻3h34 │ 7d 1% ↻Tue
  ```
  `cache` counts down to prompt-cache expiry (yellow < 5m); limits turn yellow at 80%, red at 90%; `↻` is time to reset.
- Every 5th prompt is checked against the goal (and the task's Next). Drift gets a one-line note; nothing is blocked. Off-goal work → `/lean-session:tasks idea …`, or finish and `/clear`.
- If a task session edits or commits files but leaves the task's State and Next untouched, the next prompt shows `task NNN state not updated this session` (once).
- Bulk, mechanical or long-read work can go to Codex: `/lean-session:delegate`.

### Coming back after a break

If the prompt cache has expired, your first prompt is blocked once with the rebuild cost, and a handoff is written (summary added by Haiku within ~90s). Then either:
- `/clear` → fresh, cheap session; the menu shows `↺` on the task (usually the right call), or
- press ↑ and resend → continue the old session and pay the rebuild.

### Ending

Nothing to do for a pause: the handoff is current after every turn. When the goal is reached, close it — `/lean-session:tasks close NNN done` or `/lean-session:goal done` — so a dead handoff isn't offered again. Handoffs older than 7 days are not offered.

**Every 14 days** a startup line says a review is due → `/lean-session:context-review` (+ `/lean-session:tasks sweep` in projects with tasks).

## Commands

| Command | What it does |
|---|---|
| `/lean-session:setup` | Once per machine after install: installs the status line (backs up an existing one, asks first). |
| `/lean-session:tasks` | Picker for the same slots as the menu; links the session to the chosen task. |
| `/lean-session:tasks add <title>` | New task: next free number, row (`ready`), task file when there's detail. Creates `TASKS.md` if missing. |
| `/lean-session:tasks close <NNN> done\|cancel\|consolidate <into>` | Renames the file to `DONE_`/`CANCEL_`/`CONSOLIDATE_`, moves the row to Recently closed (keeps 10), deletes the task's handoff. |
| `/lean-session:tasks idea <text>` | One line under Ideas. |
| `/lean-session:tasks sweep` | Walk the Ideas: promote to task, keep, or drop — one question round. |
| `/lean-session:tasks lint` | Check `TASKS.md` ↔ task files (numbering, statuses, Next length, orphans) and fix errors. |
| `/lean-session:goal` | Show the session goal. |
| `/lean-session:goal <new goal>` | Replace it; recommends a fresh session if it's unrelated to the work so far. |
| `/lean-session:goal task <NNN>` | Link this session to task NNN (goal, drift check and handoff follow the task). |
| `/lean-session:goal done` | Goal reached: deletes this session's handoff and stops rewriting it. |
| `/lean-session:context-review` | Scan CLAUDE.md files and memory for broken paths/imports, index gaps, duplicates, project facts in the global file and size limits; proposes minimal edits and applies only those you approve. |
| `/lean-session:delegate [task]` | Hand heavy, bounded work to a local CLI (Codex): writes a self-contained brief, runs it in the background, reviews the diff. Shows you the brief first when the task has a trade-off; the delegate never commits. |

Claude also invokes `tasks`, `goal`, `context-review` and `delegate` on its own when the conversation calls for them. Commits stay yours to ask for.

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

Try a dev checkout without installing: `claude --plugin-dir <checkout>` (disable the installed plugin first, or both sets of hooks run).
