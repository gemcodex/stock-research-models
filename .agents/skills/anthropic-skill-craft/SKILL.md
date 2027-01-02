---
name: anthropic-skill-craft
description: >-
  Guides authoring progressive-disclosure SKILL.md packages, testing local web applications with Playwright, and validating office document/spreadsheet deliverables. Use when creating or refining agent skills, running headless browser verification, or auditing xlsx/pdf/docx artifacts.
license: Apache-2.0
source_repo: anthropics/skills
source_commit: "719bc4d770751e89b8937629f83a2f87bcdef070"
verified_date: "2027-01-01"
---

# Anthropic Skill Craft

Distilled workflow from `anthropics/skills` (`skill-creator`, `webapp-testing`, and document QA patterns for `xlsx`, `pdf`, and `docx`).

## Purpose and Trigger
Activate when creating or iterating on custom Antigravity/Codex/Claude skills, verifying frontend web apps with Playwright, or auditing generated spreadsheets and documents.

## Core Workflow Steps
1. **Author lean, progressive-disclosure skills (`skill-creator`)**:
   - Capture exact intent, trigger phrases, expected outputs, and non-goals first.
   - Write YAML frontmatter with concise lowercase hyphenated `name` and a third-person `description` stating both **what** the skill does and **when** to trigger it.
   - Keep `SKILL.md` concise; move bulky manuals to `references/` and repeatable commands to `scripts/`. Call helper scripts with `--help` first instead of reading large scripts into context.
   - Draft realistic test prompts and compare outputs with and without the skill; refine the instructions based on actual failure modes.
2. **Test web apps with Playwright (`webapp-testing`)**:
   - Start or target the local server explicitly and verify readiness before assertions.
   - Test across real user flows, inspect console errors and failed network responses, and capture viewport screenshots for visual verification.
   - Check both desktop and mobile viewports (e.g., `1440x900` and `390x844`) for overflow, clipping, and interactive state transitions.
3. **Validate office artifacts (`xlsx` / `pdf` / `docx`)**:
   - For spreadsheets, prefer live formulas over hardcoded derived values and verify zero formula errors (`#REF!`, `#NAME?`, `#VALUE!`, `#DIV/0!`) via recalculation before delivery.
   - For PDFs/docs, visually inspect rendered pages for truncation, overlaps, encoding glitches, and table alignment.

## Verification Gate
- New skills pass YAML frontmatter validation (`name` matches folder, non-empty `description`) and contain zero redundant general advice or unsafe install commands.
- Web app verification reports zero console/page errors and verified layout checks across target viewports.
- Office deliverables pass formula/error checks and visual spot checks.

## Integration Notes
- Boundary: owns **skill packaging, Playwright test execution, and office artifact QA**; hand visual design intelligence/typography rules to `ui-ux-pro-max` and security auditing to `cloudflare-security-audit`.
- Note: root `anthropics/skills` lists no single root license file, while individual subfolders (`skill-creator`, `webapp-testing`, `xlsx`, etc.) ship Apache-2.0 `LICENSE.txt`.
- Compatible with Antigravity, Codex CLI, and Claude Code. No external scripts required.

## Attribution
Adapted read-only from https://github.com/anthropics/skills (per-skill Apache-2.0 License).
