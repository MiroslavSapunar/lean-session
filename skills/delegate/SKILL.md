---
name: delegate
description: Hand heavy, bounded work to a local delegate CLI (Codex, or any delegates/*.json adapter) with a self-contained brief, run it in the background, and review the result (lean-session). Use for bulk sweeps, multi-file mechanical edits, long reads to summarise, or a second-model review; or when the user says delegate / send to codex.
argument-hint: "[task]"
---

## 0. Which delegate
Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/delegates.py"`: available delegates, their adapter file and plan usage. Read the adapter JSON for its `run` template, `sandbox` values and `notes`. None available → say so and do the work here.

## 1. Delegate or keep
- **Delegate:** bulk sweeps, multi-file mechanical edits, long reads to summarise, a second-model review of your own work. Also prefer it when the Claude 5h/7d gauge is high and the delegate's is low.
- **Keep:** anything ambiguous, any design call, anything that needs this conversation, anything where the brief would be longer than the work.
- A task with a real trade-off: show the user the brief before launch. Purely mechanical: launch and report.

## 2. Brief — the whole contract
The delegate reads no CLAUDE.md, skill or memory. Write the brief to the session scratchpad directory (from the system prompt; else `mktemp -d`) as `<task>.prompt`, with `<task>` a short `[a-z0-9-]` name:
1. **Goal** in one or two lines.
2. **Scope:** exact paths in scope; what not to read or touch.
3. **Steps,** numbered, each with its check (command + expected result).
4. **Acceptance criteria.**
5. **Report** split into done / skipped / unsure. No commits.

One task per brief. Parallel runs only on disjoint paths.

## 3. Run in the background
Note `git rev-parse HEAD` first. Fill the adapter's `run` template, each value shell-quoted:
- `{repo}`: the repo root (a git repo if `needs_git_repo`);
- `{sandbox}`: the adapter's `sandbox.read` value for read-only work, else `sandbox.write` (e.g. `read-only` / `workspace-write`);
- `{prompt}`: the brief; `{out}`: `<scratchpad>/<task>.out.md`.

Run it with Bash `run_in_background`; don't poll, wait for the notification.

## 4. Review — the report is a claim
- Read the diff (`git diff`, `git status` for new files) and confirm HEAD is unchanged (a delegate commit would hide its diff). Re-run every check from the brief.
- Look for what it skipped (it won't touch what the brief didn't name) and what it added beyond scope.
- Gaps go back as a short follow-up brief, or fix them by hand.
- The delegate never commits. Commits happen in this session, after review.

Tell the user the brief's path and the review verdict.
