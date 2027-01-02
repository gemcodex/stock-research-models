---
name: gstack-ship-guard
description: >-
  Applies pre-build pressure testing, destructive-command and directory-scope guardrails, independent pre-landing branch review, and evidence-backed PR shipping. Use before risky shell operations, when auditing a branch diff, or when opening/updating pull requests.
license: MIT
source_repo: garrytan/gstack
source_commit: "1ec93813b05036cc3e3d9121818985d8acf0cbfd"
verified_date: "2027-01-01"
---

# gstack Ship Guard

Distilled workflow from `garrytan/gstack` (`office-hours`, `careful`, `guard`, `review`, and `ship`).

## Purpose and Trigger
Activate before destructive or wide-scope commands, during pre-landing branch reviews, and whenever preparing commits and Pull Requests to ensure every shipped change carries verifiable evidence.

## Core Workflow Steps
1. **Pre-build pressure test (`office-hours`)**: Before coding a big idea, isolate the single point it stands or falls on. Choose clearly: go, reshape, or investigate one missing fact first.
2. **Destructive & scope safety guard (`careful` / `guard`)**:
   - Pause and confirm before irreversible actions: force pushes, hard resets, branch deletion, recursive deletes, production writes, database drops, or pushes to `main`/`master`.
   - Scope edits strictly to the authorized repository and target directories; verify `git status` and `git branch` before committing or pushing.
3. **Pre-landing diff review (`review`)**:
   - Read the complete branch diff (including untracked/staged files) before pushing.
   - Evaluate whether a clean revert completely undoes the change and whether any unintended files or side effects slipped in.
   - Fix provable bugs immediately; surface design tradeoffs to the user instead of silently guessing.
4. **Evidence-backed PR shipping (`ship`)**:
   - Run the full relevant test/validation suite fresh before opening or updating the PR.
   - Push to a feature branch and open a PR (never merge or deploy unless the user explicitly requested it).
   - Include a crisp PR body stating scope, untouched areas, exact verification commands/results, rollback path, and any manual follow-up step (such as workflow-scope file activation).

## Verification Gate
- Branch diff contains only intended, revertible changes inside authorized directories.
- Zero destructive commands executed without explicit user authorization.
- PR description cites fresh passing test/validator outputs and notes any pending user approval or manual step.

## Integration Notes
- Enforces the GitHub safety rules (never auto-merge PRs, never push unauthorized repos like `gemcodex/aurum-hk`).
- Boundary: owns **safety guardrails, branch hygiene, and PR shipping with evidence**; hand deep multi-axis code quality scoring to `addy-production-gates` and security threat-path audits to `cloudflare-security-audit`.
- Compatible with Antigravity, Codex CLI, and Claude Code. No external scripts required.

## Attribution
Adapted read-only from https://github.com/garrytan/gstack (MIT License).
