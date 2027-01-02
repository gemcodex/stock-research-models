---
name: addy-production-gates
description: >-
  Applies production-grade engineering gates: thin vertical-slice incremental implementation, adversarial doubt-driven assumption checks, five-axis code review, and measured performance checks. Use when reviewing PRs, implementing multi-file features, or auditing high-stakes logic.
license: MIT
source_repo: addyosmani/agent-skills
source_commit: "abeb209c43eb9fff62ab078d48c16d8d11d6257c"
verified_date: "2027-01-01"
---

# Addy Production Gates

Distilled workflow from `addyosmani/agent-skills` (`incremental-implementation`, `doubt-driven-development`, `code-review-and-quality`, and `performance-optimization`).

## Purpose and Trigger
Activate when building multi-file changes, auditing PR diffs (your own, another agent's, or a human's), or validating high-stakes financial, data, or security-sensitive code.

## Core Workflow Steps
1. **Incremental thin-slice implementation**:
   - Deliver one thin, vertical, working slice at a time (`implement -> test -> verify -> expand`).
   - Keep the repository in a passing, runnable state after each slice instead of batching large unverified rewrites.
2. **Doubt-driven adversarial check**:
   - Treat confident outputs as hypotheses, not proof. Long sessions turn assumptions into false "facts".
   - Cross-examine critical assumptions (boundary values, units/currency, timezone, null/NaN handling, concurrency, backward compatibility) using a fresh-eyes reading or targeted counterexample test before trusting the result.
3. **Five-axis code review gate**:
   - **Correctness**: edge cases, off-by-one, parity across languages/modules, exact invariants.
   - **Readability**: clear naming, shallow nesting, minimal surprise, matching existing repo style.
   - **Architecture**: minimal coupling, clean seams, no speculative abstractions or unrelated refactors.
   - **Security**: input validation, safe DOM/HTML rendering, zero leaked secrets or untrusted command execution.
   - **Performance**: avoid unnecessary N+1 network/disk loops, unbounded payloads, or blocking main-thread work.
4. **Measure before optimizing**: Profile or time the bottleneck first, apply the smallest targeted fix, and verify measurable improvement without behavioral regression.

## Verification Gate
- Every slice compiles/passes unit checks before starting the next slice.
- Review comments classify findings clearly (blocking defect vs minor suggestion vs verified invariant) with exact file and line references.
- Zero unverified performance or edge-case claims.

## Integration Notes
- Native alignment with Antigravity, Codex CLI, Claude Code, and `karpathy-guidelines`.
- Boundary: owns **vertical-slice cadence, adversarial self-doubt, five-axis review, and performance discipline**; hand vulnerability-class security audits to `cloudflare-security-audit` and PR creation/guardrails to `gstack-ship-guard`.
- No external scripts required.

## Attribution
Adapted read-only from https://github.com/addyosmani/agent-skills (MIT License).
