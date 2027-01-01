---
name: spec-kit-sdd
description: >-
  Applies Spec-Driven Development (SDD) keeping executable specifications, locked project invariants (constitution), plans, and task checklists versioned as the single source of truth alongside code. Use when building multi-phase systems, managing cross-session features, or preventing code-to-spec drift.
license: MIT
source_repo: github/spec-kit
source_commit: "571736d35db0f0611f2faf90bc0703f2eb632670"
verified_date: "2027-01-01"
---

# Spec-Kit SDD

Distilled workflow from `github/spec-kit` Specification-Driven Development (`constitution -> specify -> plan -> tasks -> implement`).

## Purpose and Trigger
Activate for multi-file or multi-session projects where specifications, locked invariants, data contracts, and acceptance criteria must remain versioned and synchronized with the implementation.

## Core Workflow Steps
1. **Anchor on the constitution (locked invariants)**:
   - Record non-negotiable rules first (data sources, schema contracts, domain invariants such as `minPriceHkd: null`, safety/repo boundaries, currency formatting rules).
   - Enforce pre-implementation gates (`Phase -1`): confirm the planned change obeys every constitutional rule before writing code.
2. **Specify (`specify`)**:
   - Define **what** and **why** clearly (user outcomes, inputs/outputs, edge cases, explicit non-goals) without leaking premature implementation minutiae.
   - Mark unresolved ambiguities explicitly rather than fabricating requirements.
3. **Plan (`plan`)**:
   - Translate the spec into architecture, module interfaces, data models/contracts, compatibility risks, and concrete verification scenarios.
   - Keep specs versioned in-repo (e.g., `docs/` or `specs/<feature>/`) so code never outruns documentation.
4. **Break into ordered tasks (`tasks`)**:
   - Produce small, dependency-ordered, independently verifiable tasks derived directly from the plan, marking parallelizable items and explicit check commands.
5. **Implement and converge (`implement`)**:
   - Execute tasks sequentially/safely, update the spec if real findings alter behavior, and verify convergence between spec claims, tests, and final artifacts before closing.

## Verification Gate
- Every constitutional invariant is verified after implementation (no silent regression).
- Spec documents, data contracts, and shipped code agree on exact field names, thresholds, and edge-case behaviors.
- No orphaned task remains undocumented in the PR or handoff summary.

## Integration Notes
- Boundary: owns **versioned spec artifacts, constitution gates, and code-to-spec convergence**; hand interactive discovery interviews to `grill-and-spec` and RED-GREEN-REFACTOR coding loops to `superpowers-lifecycle`.
- Compatible with Antigravity, Codex CLI, and Claude Code. No external scripts required.

## Attribution
Adapted read-only from https://github.com/github/spec-kit (MIT License).
