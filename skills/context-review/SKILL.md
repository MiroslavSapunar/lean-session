---
name: context-review
description: Review CLAUDE.md files and auto-memory for stale, broken, duplicated or misplaced lines and propose minimal fixes (lean-session). Use when the review nudge appears, or the user asks to review, clean up or audit CLAUDE.md or memory.
---

1. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/context_scan.py" --cwd "$PWD"`. It lists every file that loads here (global, project, memory) and the mechanical findings.
2. Read those files. Beyond the scan, look for: contradictions between files, lines that are no longer true for this project, rationale or history where only the decision belongs, and memories that duplicate what the repo or CLAUDE.md already records.
3. Propose edits as one list, worst first: contradictions and stale lines, then broken paths/imports/index entries, then duplicates and misplaced lines, then size. For each: file:line, the current text, the replacement, and one line of why.
   - A fix stays about the same size as the line it replaces. The smallest edit that makes it correct.
   - Match the file's density and voice. No new sections or headings.
   - Moving a project fact out of the global file: say where it goes.
4. Apply only the edits the user approves. For memory files, also keep `MEMORY.md` in step.
5. Suggest `/doctor prompt-audit` for a check of conflicting instructions.
6. Once the user says the review is done (edits applied or consciously declined; not when deferred), record it: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/context_scan.py" --mark-reviewed`.
