---
name: ui-ux-pro-max
description: >-
  Applies structured UI/UX design intelligence covering layout hierarchy, typography, contrast, information density, resilient text, and mobile-first responsive QA. Use when building or auditing web dashboards, landing pages, financial tables, or mobile interfaces.
license: MIT
source_repo: nextlevelbuilder/ui-ux-pro-max-skill
source_commit: "c5bf3c9af7498dd38ffc0cf74b3c244208d42ea6"
verified_date: "2027-01-01"
---

# UI UX Pro Max

Distilled workflow from `nextlevelbuilder/ui-ux-pro-max-skill` design-system reasoning and responsive UI principles.

## Purpose and Trigger
Activate when designing, building, or polishing web interfaces, analytical dashboards, HTML reports, or mobile-responsive layouts to avoid generic, cramped, or overflowing AI UI output.

## Core Workflow Steps
1. **Lock a cohesive design system before writing markup**:
   - Define the product pattern first (e.g., data-dense financial dashboard, editorial report, interactive screener) and match palette, surface elevation, and typography scale to the domain.
   - Restrict palette to one primary surface, subtle borders/dividers, high-contrast body text, and semantic accent colors for positive/negative/warning states.
   - Ensure consistent numeric alignment (`tabular-nums` for prices, percentages, and financial columns) and explicit decimal precision rules.
2. **Design resilient, compact text and tables**:
   - Guard against long CJK/English labels, wrapping pills, narrow mobile columns, and horizontal scrollbars (`scrollWidth <= clientWidth` on mobile `390x844`).
   - Keep critical actions and status summaries scannable above the fold; move dense provenance or verbose footnotes into compact sub-captions or collapsible panels.
   - Use semantic HTML (`button`, `label`, `table`, `th`, `main`, `nav`) with clear focus states and readable tap targets (at least 44px touch height where practical).
3. **Verify accessibility and dual-viewport rendering**:
   - Check WCAG AA contrast on text, badges, and interactive controls across light and dark modes (if supported).
   - Inspect both desktop (`1440x900`) and mobile (`390x844`) viewports for zero clipping, zero text overlap, and clean tab/grid distribution.

## Verification Gate
- Typography uses consistent hierarchy with `tabular-nums` on aligned financial/metric values.
- Desktop (`1440x900`) and mobile (`390x844`) layouts show zero unintended horizontal overflow and crisp contrast.
- Empty, loading, stale, and error states render explicitly instead of blank containers or `NaN`/`undefined`.

## Integration Notes
- Pairs with `modern-web-guidance` for current HTML/CSS/JS standards and `anthropic-skill-craft` for automated Playwright verification.
- Boundary: owns **visual hierarchy, responsive layout, typography, and UX/accessibility quality**; hand standalone architecture/system diagrams to `archify-diagrams`.
- Compatible with Antigravity, Codex CLI, and Claude Code. No external scripts required.

## Attribution
Adapted read-only from https://github.com/nextlevelbuilder/ui-ux-pro-max-skill (MIT License).
