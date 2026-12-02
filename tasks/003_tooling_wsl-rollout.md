# lean-session#003 — WSL rollout of the task workflow
category: tooling

## Goal
Bring the WSL workspaces onto the plugin's task workflow (0.3.1+) and retire the old user-level skills, so every machine runs the same plugin and no `save-session`/`tasks` user skill remains. Carries the open steps of 001.

## Context
- `tasks/DONE_001_tooling_m5-task-workflow.md` — spec, decisions, plan steps 5–6.
- Install/update steps: `README.md` "Install on a machine".
- WSL user `tasks` skill: `~/.claude/skills/tasks/SKILL.md` (WSL); `save-session` skill (this machine).

## Decisions
- Migration = once-per-project-per-version setup check; Claude converts, lint verifies; no migration script. (user, from 001)

## Plan
1. WSL: plugin updated to 0.3.1; migrate one workspace, check the menu.
2. Migrate the remaining WSL workspaces.
3. Retire old skills (`save-session` here, WSL `tasks`); README, bump version.
4. WSL session: domain rules → modding `CLAUDE.md`s.

## Acceptance
- A WSL workspace migrated with no lost rows; menu works there.
- All WSL workspaces pass `tasks_lint.py` with 0 errors.
- No user-level `tasks`/`save-session` skill on either machine.

## State / next step
001 closed; plugin update on WSL in progress. Next: migrate one WSL workspace on 0.3.1.

## Spin-offs
- —
