---
name: superpowers-lifecycle
description: >-
  Enforces disciplined engineering execution across planning, root-cause-first debugging, red-green-refactor TDD, and fresh command verification before claiming completion. Use when implementing features, fixing bugs, running multi-step refactors, or preparing work to commit.
license: MIT
source_repo: obra/superpowers
source_commit: "522986dabe61efd8bee711a6ffe30df679cf6195"
verified_date: "2027-01-01"
---

# Superpowers Lifecycle

Distilled workflow from `obra/superpowers` (`systematic-debugging`, `test-driven-development`, `writing-plans`, and `verification-before-completion`).

## Purpose and Trigger
Activate on any non-trivial bug fix, feature implementation, test failure, or multi-step plan to prevent shotgun debugging, untested edits, and premature completion claims.

## Core Workflow Steps
1. **Write bite-sized plans (`writing-plans`)**: Before editing code for a multi-step task, map exact file boundaries, signatures, spec values, and verification commands. Flag independent subsystems so each plan ships working, testable software on its own (DRY, YAGNI).
2. **Systematic debugging — root cause first**: Never propose fixes before completing Phase 1 investigation:
   - Read complete error messages, stack traces, line numbers, and exit codes.
   - Reproduce the failure consistently with exact commands.
   - Trace the failing data/control path backward to the originating defect rather than patching symptoms.
   - If two targeted fixes fail, stop and re-examine the underlying architecture or assumptions before trying a third.
3. **Test-Driven Development (RED-GREEN-REFACTOR)**:
   - **RED**: Write a focused failing test covering the desired behavior or bug symptom, and run it to confirm it fails for the expected reason.
   - **GREEN**: Write the minimal production code required to make the test pass (no speculative extras).
   - **REFACTOR**: Clean up duplication while keeping all tests green.
   - Skip strict test-first only for throwaway prototypes, generated assets, or pure config docs.
4. **Verification before completion**: Run the **full** proof command fresh in the current turn before claiming work passes, is fixed, or is ready:
   - Identify the exact command that proves the claim.
   - Execute it completely and inspect exit code, failure counts, and key output lines.
   - Only state success alongside the fresh command evidence; otherwise report the exact remaining gap.

## Verification Gate
- Root cause is documented before applying bug fixes (zero blind symptom patches).
- Tests demonstrate both failure (or regression coverage) and passing fresh output in the current run.
- Completion claims cite exact exit codes and pass/fail/skip counts from this session.

## Integration Notes
- Reinforces `karpathy-guidelines` Principle 3 (Surgical Changes) and Principle 4 (Goal-Driven Execution).
- Boundary: owns **how code changes are planned, debugged, tested, and verified locally**; hand PR packaging/safety guards to `gstack-ship-guard` and multi-axis code review to `addy-production-gates`.
- Compatible with Antigravity, Codex CLI, and Claude Code. No external scripts required.

## Attribution
Adapted read-only from https://github.com/obra/superpowers (MIT License).
