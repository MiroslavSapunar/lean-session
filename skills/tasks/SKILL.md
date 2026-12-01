---
name: tasks
description: Pick, add, close, sweep or lint the project's tasks (TASKS.md + tasks/NNN_*.md) (lean-session). Use when the user asks what to work on, wants to start/close/add a task, capture an idea, sweep ideas, or when the session-start menu or review nudge points here.
argument-hint: "[add <title> | close <NNN> done|cancel|consolidate <into> | idea <text> | sweep | lint]"
---

Scripts: `P="${CLAUDE_PLUGIN_ROOT}/scripts"` (if not expanded, take `installPath` of `lean-session@lean-session` from `~/.claude/plugins/installed_plugins.json`). Session id: `${CLAUDE_SESSION_ID}`. Project root = the directory holding `TASKS.md` (git top-level, else `$PWD`).

## Format (single source)

`TASKS.md` is the list only; every detail lives in the task file.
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
- Task file `tasks/NNN_<category>_<slug>.md`: `# <project>#NNN — <title>`, then `category: <c>` (+ ` · Depends: <NNN>`), then sections Goal, Context, Decisions, Plan, Acceptance, State / next step, Spin-offs. A row without a file is fine until the task has detail.
- Status and priority live **only in the row**. Priority `P1`–`P3`, no manual ordering. Status: `ready`, `active`, `waiting-user`, `blocked(<ref>)`; closed = `done`, `cancelled`, `consolidated`.
- Numbers never reused: `python3 "$P/tasks_lint.py" --next --cwd <root>`.
- Next cell ≤ 90 chars. No dates anywhere — git is the record.
- What a task is: one actionable change with a clear done. Investigate / apply / test are plan steps of one task, not separate tasks. A spin-off or new sub-goal is one Ideas line until the user picks or promotes it.
- Recommended cap: 5 open tasks (blocked and waiting count). Over it: say so once and suggest a demotion to an idea or a cancel; never block.

## Commands

- **No argument — pick.** Run `python3 "$P/tasks_menu.py" --cwd <root>` (JSON slots). Ask with AskUserQuestion: one option per slot (label `NNN title`, description `P · Next`, mark the neglected one), plus "New goal". On a pick run `python3 "$P/handoff.py" --task ${CLAUDE_SESSION_ID} <root> <NNN>`, then read the task file and state its State / next step in one line. No `TASKS.md` → offer `add`.
- **add <title>** — ask only what's missing (category, P). Number from `--next`. Create the row (status `ready`, Next = first step) and, if there is detail, the task file from the template. No `TASKS.md` yet → create it with the header above. Check the cap.
- **close <NNN> done|cancel|consolidate <into>** — `git mv` the file to `DONE_`/`CANCEL_`/`CONSOLIDATE_<NNN>_…` (plain `mv` outside git); for consolidate, append a pointer line to the target task's Decisions. Remove the row; add `- NNN <title> — done|cancelled|→ <into>` at the top of Recently closed, keep 10. If this session works on NNN, run `python3 "$P/handoff.py" --done ${CLAUDE_SESSION_ID} <root>`; otherwise delete `handoffs/<project-slug>/task-NNN.md` under `${XDG_STATE_HOME:-~/.local/state}/lean-session/` if present.
- **idea <text>** — one line under Ideas: `- <category>: <text> (from <task or session>)`.
- **sweep** — list the Ideas lines and ask one AskUserQuestion round (multiSelect per batch of ≤ 4): promote to task (→ `add`), keep, drop. Apply in one edit.
- **lint** — `python3 "$P/tasks_lint.py" --cwd <root>`; fix every error (errors must be 0 before committing task files). Warnings are advice.

After any edit run lint. Don't commit unless the user asks.
