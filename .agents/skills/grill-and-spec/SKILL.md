---
name: grill-and-spec
description: >-
  Stress-tests plans via structured frontier interviews (design tree), synthesizes conversation decisions into testable specs at the highest existing seam, and identifies module-deepening refactors. Use when requirements are ambiguous, planning a new feature, or auditing codebase architecture before coding.
license: MIT
source_repo: mattpocock/skills
source_commit: "558baad362af1352fb24c7998d758ba15ed8d581"
verified_date: "2027-01-01"
---

# Grill and Spec

Distilled workflow from `mattpocock/skills` (`grilling`, `grill-me`, `grill-with-docs`, `to-spec`, and `improve-codebase-architecture`).

## Purpose and Trigger
Activate when requirements carry unresolved tradeoffs, when designing a new feature or refactor, or when turning an exploratory conversation into an executable specification without guessing.

## Core Workflow Steps
1. **Separate facts from decisions**: Look up repo facts, file paths, schemas, and tool constraints yourself (use a research subagent if broad). Never ask the user to look up anything inspectable in the workspace.
2. **Map the design tree in rounds**: Identify the **frontier** — decisions whose prerequisites are already settled. Ask the entire frontier in one round, numbering each question with a concise recommended answer phrased so "yes" accepts it. Wait for answers before asking dependent downstream questions.
3. **Stop at an empty frontier**: Do not begin implementation until every branch of the design tree is resolved and nothing remains silently assumed.
4. **Synthesize to a spec (`to-spec`)**: Once aligned, stop interviewing and write the spec directly using the repo's existing domain vocabulary and ADRs. Sketch test seams first — prefer existing seams and the highest seam possible.
5. **Deepen architecture when refactoring**: Evaluate modules using **module**, **interface**, **depth**, **seam**, **adapter**, **leverage**, and **locality**. Apply the deletion test ("the interface is the test surface"; one adapter is a hypothetical seam, two adapters make it real) to turn shallow wrappers into deep, testable modules.

## Verification Gate
- Every open design branch is either explicitly answered by the user or backed by verified workspace facts.
- The resulting spec names exact file boundaries, invariants, and highest-level test seams with zero unverified assumptions.
- Architecture proposals reduce interface surface area rather than adding speculative layers.

## Integration Notes
- Pairs with `karpathy-guidelines` Principle 1 (Think Before Coding) and Principle 2 (Simplicity First).
- Boundary: handles **discovery, interviewing, and module-depth design**; hand structured spec-versioning (`constitution -> specify -> plan -> tasks`) to `spec-kit-sdd` and TDD/debugging execution to `superpowers-lifecycle`.
- Compatible with Antigravity, Codex CLI, and Claude Code. No external scripts required.

## Attribution
Adapted read-only from https://github.com/mattpocock/skills (MIT License).
