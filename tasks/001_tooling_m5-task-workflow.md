# lean-session#001 — M5 task workflow
category: tooling

## Goal
The plugin carries the whole work-tracking loop so no user-level `save-session` or `tasks` skill is needed: tasks live in each project, a session starts by picking one from a short menu that also resurfaces neglected work, decisions are written into the task when made, and a rolling handoff continues a task across sessions until its goal is reached. Same plugin on every machine; tasks are per project, never synced.

## Context
- `scripts/session_start.py` (handoff load, startup notes), `scripts/prompt_submit.py` (goal capture, drift), `scripts/handoff.py` (Stop: rolling handoff, cost log), `scripts/common.py` (`handoff_dir`, state).
- Prior art: user `tasks` skill (WSL, `~/.claude/skills/tasks/SKILL.md`), user `save-session` skill (this machine).

## Decisions
- Tasks live in the project (`TASKS.md` at the project root), not in plugin state — versioned with the work, git gives staleness, Codex reads by path. Non-git folders work with mtime fallback. (user + Claude)
- Hybrid storage: `TASKS.md` is the list only (one row per task, ideas, recently closed); every detail lives in `tasks/NNN_category_slug.md`. A task row without a file is allowed until it has detail. (user)
- No manual ordering: priority `P1`–`P3` + staleness from git. (user)
- WIP cap 5 open tasks is a recommendation, not enforced: over the cap → one warning line; legacy projects over it are fine. Cap counts blocked/waiting. (user)
- Menu both ways: SessionStart list (zero tokens) and `/lean-session:tasks` picker (AskUserQuestion). (user)
- Existing `tasks/INDEX.md` workspaces migrate once; the plugin reads only the new format. (user)
- Handoff ≠ task selection: the handoff continues one goal across sessions; it is keyed to its task and cleared when the goal is reached. (user)
- "Goal reached" is explicit (task closed or `/lean-session:goal done`), never inferred by Haiku — a wrong guess deletes a live handoff or keeps a dead one. (Claude)
- Task State / next step = curated, in git, persists. Handoff = mechanical, machine-local, ephemeral. No content copied between them. (Claude)
- Plugin owns mechanics (format, menu, cap, nudges, lint); project `CLAUDE.md` owns domain rules (categories, Codex run naming, cross-workspace contracts). (Claude)
- Neglected = untouched ≥ 5d (`neglect_after_days`), a suggestion slot, not a rule. (user)
- Status and P live in the `TASKS.md` row only; the task file header keeps `category` (+ `Depends`). (user)
- Picking a task never edits `TASKS.md`; status → `active` at the first checkpoint. (user)
- Gate A accepted: one ad-hoc handoff per project · `latest.md`/per-sid copies dropped · migrated tasks start P2 · non-git staleness = file mtime · WSL domain rules move to modding `CLAUDE.md`s (WSL session). (user)
- Migration = once-per-project-per-version setup check; Claude converts, lint verifies; no migration script. (user)
- Free text that matches a task is linked only explicitly: `/lean-session:goal task NNN` sets the session's task and moves `adhoc.md` → `task-NNN.md`; Claude offers it in one line. Never auto-matched. (user)
- SessionStart `systemMessage` is displayed to the user (step 0 verified) — menu goes there. (verified)
- `templates/TASKS.md` + `templates/task.md` are the format; skill and session rules point there; lint errors on open task files off that shape, Ideas format is a warning. (user + Claude)
- Setup check marker (`setup.json`, slug → version) is written whenever the check runs: a declined migration is re-offered only on the next version. (user)

## Spec

### Files
`TASKS.md`:
```markdown
# <project> tasks
| # | Task | P | Status | Next (one line) |
|---|------|---|--------|-----------------|
| 014 | [Samnite War](tasks/014_script_samnite-war.md) | P1 | active | wire the war trigger (step 3) |
| 015 | tooltip font size | P2 | ready | — |

## Ideas
- <category>: <idea> (from <where>)

## Recently closed
- 013 log review script — done
```
- Task file template = the WSL skill's (Goal, Context, Decisions, Plan, Acceptance, State / next step, Spin-offs), header `category: …` (+ `Depends:`); status and P live in the row only.
- Numbering: NNN per project, never reused (highest existing incl. DONE_/CANCEL_/CONSOLIDATE_ + 1).
- Status: `ready`, `active`, `waiting-user`, `blocked(<ref>)`, `done`, `cancelled`, `consolidated`. Closing = `git mv` to `DONE_`/`CANCEL_`/`CONSOLIDATE_` prefix, row → Recently closed (keep 10).
- Next cell ≤ 90 chars; no dates anywhere (git is the record).

### Rules the plugin injects (session-start context, one short block)
- A spin-off / new sub-goal → one Ideas line. Never a task file. It becomes a task only when picked from the menu or explicitly promoted by the user.
- Creating a task when 5+ are open → mention the cap once and suggest a demotion; don't block.
- A decision → the task's Decisions, at the moment it is made. At each checkpoint (commit, gate, end of a plan step) → overwrite State / next step and the row's Next cell.
- One task = one actionable change; investigate/apply/test are plan steps (WSL skill's "What a task is" carries over verbatim).

### Staleness
- Last touched = newest commit date among: the task's row line in `TASKS.md` (`git blame`) and its task file (`git log -1`). Uncommitted edits count as now.
- Non-git: task file mtime; a row without a file has no staleness and never fills the neglected slot.

### Session-start menu (`session_start.py`, source startup|clear)
Shown as `systemMessage` and mirrored in `additionalContext`:
```
c  continue: fix statusline cache colour      (ad-hoc handoff, 2h ago)
1 ↺ 014 Samnite War · P1 · wire the war trigger
2   017 UI tooltips · P1
3   009 log parser · P3 · untouched 41d       ← neglected
   or type a new goal
```
- `c`: only when an ad-hoc (no task) handoff is fresh.
- 1–2: open tasks by P, then `active` before `ready`, then most recently touched. `blocked`/`waiting-user` are excluded from slots but count toward the cap.
- 3: the least recently touched open task not already shown, only if untouched ≥ `neglect_after_days` (option, default 5); otherwise a third priority slot.
- `↺` = that task has a fresh handoff.
- No `TASKS.md` → today's behaviour (first prompt = goal), plus one line: "no TASKS.md — /lean-session:tasks to start one".
- Over the cap → one warning line under the menu.

### Goal mapping (`prompt_submit.py`)
- First prompt exactly `1`–`3` → `sess.task = NNN`, goal = `"<ref>#NNN — <title>"`, load the task file's State and the task's handoff if any. No `TASKS.md` edit.
- `c` → load the ad-hoc handoff, goal = its goal (replaces today's `pending_goal` and the "confirm or set a new goal" startup text).
- Free text → new goal as today; context tells Claude to check whether it matches an open task or idea and say so in one line.
- Drift check compares against the task title + Next when `sess.task` is set.

### Handoffs (`handoff.py`, `common.py`)
- Path: `handoffs/<project-slug>/task-NNN.md` when `sess.task` is set, else `adhoc.md` (one per project; last ad-hoc session wins). `latest.md` and per-sid copies removed.
- Same content as today (goal, resume id, files touched, last prompts, Haiku summary).
- Cleared when: the task is closed (the `tasks` skill deletes it; `session_start` also deletes handoffs whose task is closed or missing), or `/lean-session:goal done` (sets `sess.done`, deletes the handoff). With `sess.done` the Stop hook stops rewriting it.
- Expiry `handoff_max_age_days` (7) unchanged.

### Stop nudge
Once per session, as `systemMessage`: when `sess.task` is set, the session committed or edited files, and neither the row's Next cell nor the file's State / next step changed since the session started → "task 014 state not updated this session".

### `/lean-session:tasks` skill
No argument → AskUserQuestion picker (same slots as the menu, max 4 options). Subcommands: `add`, `close <NNN> done|cancel|consolidate <into>`, `idea <text>`, `sweep` (walk Ideas: promote / keep / drop, one question round), `lint`. Carries the format and rules above as its single source.
- `scripts/tasks_lint.py`: row ↔ file consistency, numbering, statuses, Next length, cap. Errors must be 0 before commit.
- Sweep nudge: piggybacks the `review_every_days` startup line ("review due: context-review + tasks sweep").

### Migration + setup check (`session_start.py`, no script)
Runs once per project per plugin version (marker in plugin state). Legacy `tasks/INDEX.md` without `TASKS.md` → one context instruction: Claude converts after user OK (Idea cell → Next, add `P2`, `Depends` into file header, status/P stripped from headers, Ideas + Recently closed copied, `INDEX.md` removed), then `tasks_lint` must pass and Claude says "re-rank now". Soft checks (rows without P, over cap) → one line, never auto-fixed. No silent edits.

### Retire
- This machine: delete `~/.claude/skills/save-session/`. WSL: delete `~/.claude/skills/tasks/` after migration; move its domain rules (categories, Codex run naming, cross-workspace) into the modding repos' `CLAUDE.md`.
- README: Usage section rewritten around the menu; feature row (g) Task workflow.

## Plan
0. ~~Prep: verify SessionStart `systemMessage` display. Gate A on this spec.~~ done
1. Format + `tasks_lint.py` + tests; this repo's `TASKS.md` is the first fixture.
2. Staleness + session-start menu + goal mapping (+ tests in `test_hooks.py`).
3. Task-keyed handoffs, clearing, `goal done`.
4. Stop nudge, `tasks` skill, sweep nudge.
5. ~~Setup check + version marker~~ done; first run on one WSL workspace, then the rest.
6. Retire old skills, README, bump version. 6b (WSL session): domain rules → modding `CLAUDE.md`s, delete WSL `tasks` skill.

## Acceptance
- All `tests/test_*.py` pass; lint 0 errors on this repo.
- Fresh session here shows the menu; `1` sets the goal to 001; `/clear` shows `↺` on 001; closing 001 removes its handoff.
- A WSL workspace migrated with no lost rows; menu works there.

## State / next step
Steps 0–4 done; step 5 built: templates + lint shape check, `setup.json` version marker, migration instruction. Next: release (bump + install), then first migration on one WSL workspace.

## Spin-offs
- —
