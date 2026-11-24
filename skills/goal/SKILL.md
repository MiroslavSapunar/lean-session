---
name: goal
description: Show or reset this session's goal (lean-session). Use when the user says the goal changed, or asks what the session goal is.
argument-hint: "[new goal]"
---

Session state lives in `${XDG_STATE_HOME:-~/.local/state}/lean-session/sessions/<session_id>.json` (field `goal`). The current session id is `${CLAUDE_SESSION_ID}`.

- No argument: read and print the goal in one line.
- With an argument (`$ARGUMENTS`): set `goal` to it with a short python3 one-liner that loads, updates and rewrites the JSON (keep other fields). Confirm in one line.

If the new goal is unrelated to the work already done in this session, say so and recommend a fresh session instead: the handoff is written automatically, then `/clear`.
