# lean-session#002 — effort/model routing from the cost log
category: tooling

## Goal
Spend less per session by routing work to the cheapest setting that does it well: lower effort, Sonnet, or a Codex delegate. Rules come from judgement first and are checked against per-turn data after a week.

## Context
- Cost log: `~/.local/state/lean-session/costs.jsonl`; writer `scripts/handoff.py` `log_turn`, turn shape `scripts/transcript.py` `last_turn`.
- Baseline (237 turns, 38 sessions, $66): all Opus 5.5 medium; median turn $0.18, top quarter of turns = 61% of spend; cache hit ~97%, ctx < 20%.

## Decisions
- The log has no model/effort variation, so routing can't be inferred from it; set rules by judgement and add turn-shape fields to check them. (user)
- Routing rules: low effort for menu picks, checkpoints, commits; bulk/mechanical work → Codex delegate; Opus medium for building and research. (user)
- Each costs.jsonl row also carries `out_tok`, `tools`, `delegated` (Agent calls + `codex exec` runs) and `total_usd`. (Claude)

## Plan
1. ~~Baseline analysis of costs.jsonl~~ done
2. ~~Log turn shape (out_tok, tools, delegated) — release 0.3.2~~ done
3. Collect ~1 week of rows on 0.3.2 while applying the routing rules.
4. Re-analyse: cost per turn by shape and delegated vs not; confirm or change the rules.
5. Write the confirmed rules where they act (CLAUDE.md / delegate skill).

## Acceptance
- A week of 0.3.2 rows with turn-shape fields.
- Routing rules backed by that data, written where Claude reads them.

## State / next step
0.3.2 logs turn shape; baseline recorded in Context. Next: after ~1 week on 0.3.2, re-analyse costs.jsonl (rows with `out_tok`).

## Spin-offs
- —
