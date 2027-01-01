---
name: ecc-context-harness
description: >-
  Manages agent context budgets, strategic phase-boundary compaction, checkpointing, and deterministic delivery gates. Use in long multi-phase sessions, cross-account handoffs, or when verifying that quality checks and learning logs are complete before finishing.
license: MIT
source_repo: affaan-m/ECC
source_commit: "d2ea884e813acaef74362f09a53f4a5d6626ecdd"
verified_date: "2027-01-01"
---

# ECC Context Harness

Distilled workflow from `affaan-m/ECC` (`context-budget`, `strategic-compact`, and `delivery-gate`).

## Purpose and Trigger
Activate during long multi-phase engineering or research tasks, cross-account handoffs (`1030` / `1031` / Codex), or before declaring a milestone done when context degradation or skipped checks are risks.

## Core Workflow Steps
1. **Respect the live context budget (`context-budget`)**:
   - Keep active rules and skills lean; rely on progressive disclosure instead of bulk-loading full docs or raw logs into context.
   - Route live capacity checks to the active harness meter instead of scanning unrelated files.
   - Bound noisy shell outputs (`--name-only`, `--log-failed`, `head`/`tail`, `--limit N`).
2. **Compact strategically at phase boundaries (`strategic-compact`)**:
   - Prefer checkpointing between logical phases (`research -> plan -> implement -> verify`), never mid-edit.
   - Write a durable checkpoint summary before compacting or handing off: locked decisions, exact file paths, commit/version SHAs, verified test outputs, and next concrete action.
   - Avoid relying on arbitrary auto-compaction to preserve invariants.
3. **Run deterministic delivery gates (`delivery-gate`)**:
   - Rely on machine-verifiable facts rather than intuition: file timestamps, non-empty outputs, clean `git status`, zero secret leaks, and actual command exit codes.
   - Watch for rationalization phrases ("should work", "probably passes", "seems fine") and replace them with fresh checks.
   - Capture repeatable lessons in concise skill/rule notes or the project sync log so future sessions start sharper.

## Verification Gate
- Phase checkpoints persist exact versions, modified paths, test evidence, and open gaps (e.g., cross-account sync log updated when applicable).
- Output sizes and loaded rules stay strictly within platform context budgets (per-file rule cap under 24 KB).
- Final delivery passes deterministic checks rather than prose assurances.

## Integration Notes
- Pairs directly with the `cross-account-handoff` skill for `1030` / `1031` / Codex continuity (never touch protected 6A relay state files unless explicitly tasked).
- Boundary: owns **context hygiene, compaction checkpoints, and harness-level completion discipline**; hand domain TDD/debugging to `superpowers-lifecycle` and PR mechanics to `gstack-ship-guard`.
- Compatible with Antigravity, Codex CLI, and Claude Code. No external scripts required.

## Attribution
Adapted read-only from https://github.com/affaan-m/ECC (MIT License).
