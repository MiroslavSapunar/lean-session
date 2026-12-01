---
name: goal
description: Show, reset or close this session's goal (lean-session). Use when the user says the goal changed, the goal is reached/done, or asks what the session goal is.
argument-hint: "[new goal | done | task <NNN>]"
---

Session state lives in `${XDG_STATE_HOME:-~/.local/state}/lean-session/sessions/<session_id>.json` (field `goal`). The current session id is `${CLAUDE_SESSION_ID}`.

- No argument: read and print the goal in one line.
- `done`: the goal is reached. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/handoff.py" --done ${CLAUDE_SESSION_ID} "$PWD"` — it deletes this session's handoff and stops rewriting it. Only on the user's word, never inferred. If the session works on a task, also update its State / next step and Next cell.
- `task <NNN>`: link this session to an open task. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/handoff.py" --task ${CLAUDE_SESSION_ID} "$PWD" <NNN>` — it sets the goal to the task and moves this session's ad-hoc handoff to the task.
- Any other argument (`$ARGUMENTS`): set `goal` to it with a short python3 one-liner that loads, updates and rewrites the JSON (keep other fields). Confirm in one line.

If the new goal is unrelated to the work already done in this session, say so and recommend a fresh session instead: the handoff is written automatically, then `/clear`.
