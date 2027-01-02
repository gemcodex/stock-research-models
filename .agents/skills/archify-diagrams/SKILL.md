---
name: archify-diagrams
description: >-
  Designs clear, evidence-backed system architecture, workflow, sequence, data-flow, and PR walkthrough diagrams with explicit roles, failure guards, and drift checks. Use when explaining a codebase, mapping data pipelines, or documenting a pull request visually.
license: Apache-2.0
source_repo: tt-a1i/archify
source_commit: "8eac8a23ad43c1747da7ded807f40b9cecac1c3a"
verified_date: "2027-01-01"
---

# Archify Diagrams

Distilled workflow from `tt-a1i/archify` (evidence-based repository diagrams, workflow visualization, failure-path clarity, and PR walkthroughs).

## Purpose and Trigger
Activate when asked to visualize an architecture, data pipeline, agent workflow, state lifecycle, or branch diff, or when checking whether documentation diagrams drifted from actual code.

## Core Workflow Steps
1. **Pick the right diagram form**:
   - **Architecture / Pipeline**: component boundaries, data stores, external APIs, and trust edges.
   - **Workflow / Swimlane**: actor/account lanes, trigger conditions, decision gates, and handoffs.
   - **Sequence / State**: request-response ordering, retries, timeouts, and terminal states.
   - **PR Walkthrough**: before/after diff focused strictly on touched modules and invariants.
2. **Ground every node in repository evidence**:
   - Verify file paths, endpoint hosts, workflow cron schedules, and data schemas against actual files before drawing.
   - Give every node a clear role and short sublabel; avoid vague boxes like "Process" or "Handler".
   - Always draw the decisive **guard, failure, or fallback path** (e.g., rate-limit backoff, `workflow`-scope staging fallback, stale-data rejection) alongside the happy path.
3. **Render cleanly and check drift**:
   - For markdown outputs/artifacts, produce valid Mermaid syntax (quote labels containing parentheses/brackets, avoid HTML inside Mermaid labels, stick to supported types: `flowchart`, `sequenceDiagram`, `stateDiagram-v2`, `classDiagram`, `erDiagram`, `xychart-beta`).
   - For rich interactive standalone visuals, prefer clean self-contained HTML + inline SVG following `generative_ui` conventions (zero broken external fonts/CDNs).
   - Compare diagram nodes against current repo files whenever workflows change to catch drift early.

## Verification Gate
- Every depicted component, edge, and fallback path traces to a real file, script, or verified spec.
- Diagram syntax is clean and legible without overlapping labels, truncated text, or unsupported syntax.
- Key constraints or timing caveats sit in 1–3 concise callout notes rather than crowding diagram nodes.

## Integration Notes
- Boundary: owns **architectural/workflow diagrams, failure-path clarity, and PR visual walkthroughs**; hand product UI/dashboard styling to `ui-ux-pro-max`.
- Compatible with Antigravity, Codex CLI, and Claude Code. No external scripts or MCP server required (works standalone).

## Attribution
Adapted read-only from https://github.com/tt-a1i/archify (Apache-2.0 License).
