#!/usr/bin/env python3
"""Stdlib-only validator for repository AI workflow assets and secret hygiene."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_SKILLS = [
    "grill-and-spec",
    "superpowers-lifecycle",
    "ecc-context-harness",
    "anthropic-skill-craft",
    "ui-ux-pro-max",
    "spec-kit-sdd",
    "gstack-ship-guard",
    "addy-production-gates",
    "archify-diagrams",
    "cloudflare-security-audit",
]

REQUIRED_FRONTMATTER_KEYS = ("name", "description", "license", "source_repo")
MAX_RULE_BYTES = 24_000
MAX_SKILL_BYTES = 8_000

# High-confidence credential signatures (built dynamically to avoid self-matching)
SECRET_PATTERNS = [
    ("GitHub classic PAT", re.compile("ghp_" + "[A-Za-z0-9]{20,}")),
    ("GitHub fine-grained PAT", re.compile("github_pat_" + "[A-Za-z0-9_]{20,}")),
    ("Google API key", re.compile("AIza" + "Sy[A-Za-z0-9_-]{30,}")),
    ("Private key header", re.compile("-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE " + "KEY-----")),
]

BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf",
    ".xlsx", ".xls", ".zip", ".gz", ".tar", ".sqlite", ".db",
    ".woff", ".woff2", ".ttf", ".eot",
}


def parse_frontmatter(text: str) -> dict[str, str]:
    """Parse minimal top-level YAML frontmatter without third-party packages."""
    lines = text.splitlines()
    if len(lines) < 3 or lines[0].strip() != "---":
        raise ValueError("missing opening YAML frontmatter delimiter '---'")
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise ValueError("missing closing YAML frontmatter delimiter '---'")

    fields: dict[str, str] = {}
    current_key: str | None = None
    for raw_line in lines[1:end_idx]:
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        if raw_line.startswith((" ", "\t")) and current_key is not None:
            fields[current_key] = (fields[current_key] + " " + raw_line.strip()).strip()
            continue
        if ":" not in raw_line:
            continue
        key, val = raw_line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if val in (">-", ">", "|", "|-"):
            val = ""
        fields[key] = val.strip('"').strip("'")
        current_key = key
    return fields


def check_workflow_yaml(path: Path, errors: list[str]) -> None:
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        errors.append(f"Empty workflow file: {path.relative_to(ROOT)}")
        return
    required_markers = ("name:", "on:", "permissions:", "jobs:", "steps:", "actions/checkout@")
    for marker in required_markers:
        if marker not in text:
            errors.append(f"Workflow {path.relative_to(ROOT)} missing required key '{marker}'")
    if "contents: write" in text:
        errors.append(f"PR quality gate workflow {path.relative_to(ROOT)} must stay read-only (no contents: write)")
    try:
        import yaml  # type: ignore
    except ImportError:
        return
    try:
        parsed = yaml.safe_load(text)
    except Exception as exc:
        errors.append(f"Invalid YAML in {path.relative_to(ROOT)}: {exc}")
        return
    if not isinstance(parsed, dict) or "jobs" not in parsed:
        errors.append(f"Workflow {path.relative_to(ROOT)} did not parse to a valid mapping with 'jobs'")


def iter_repo_text_files() -> list[Path]:
    """Return tracked and untracked (non-ignored) repo files excluding data/ and binaries."""
    res = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0:
        rel_paths = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    else:
        rel_paths = [
            str(p.relative_to(ROOT))
            for p in ROOT.rglob("*")
            if p.is_file() and ".git" not in p.parts
        ]
    out: list[Path] = []
    for rel in rel_paths:
        p = ROOT / rel
        if not p.is_file():
            continue
        if Path(rel).parts and Path(rel).parts[0] == "data":
            continue
        if p.suffix.lower() in BINARY_SUFFIXES:
            continue
        out.append(p)
    return out


def main() -> int:
    errors: list[str] = []

    # 1. AGENTS.md and CLAUDE.md
    agents_path = ROOT / "AGENTS.md"
    if not agents_path.is_file():
        errors.append("Missing AGENTS.md")
    else:
        size = agents_path.stat().st_size
        if size == 0 or size >= MAX_RULE_BYTES:
            errors.append(f"AGENTS.md size out of range: {size} bytes (must be 1..{MAX_RULE_BYTES - 1})")

    claude_path = ROOT / "CLAUDE.md"
    if not claude_path.is_file() or claude_path.stat().st_size == 0:
        errors.append("Missing or empty CLAUDE.md")

    # 2. All 10 skills under .agents/skills/
    for skill_name in EXPECTED_SKILLS:
        skill_file = ROOT / ".agents" / "skills" / skill_name / "SKILL.md"
        if not skill_file.is_file():
            errors.append(f"Missing skill file: {skill_file.relative_to(ROOT)}")
            continue
        size = skill_file.stat().st_size
        if size == 0 or size >= MAX_SKILL_BYTES:
            errors.append(f"{skill_file.relative_to(ROOT)} size out of range: {size} bytes (must be 1..{MAX_SKILL_BYTES - 1})")
        text = skill_file.read_text(encoding="utf-8")
        try:
            fm = parse_frontmatter(text)
        except ValueError as exc:
            errors.append(f"{skill_file.relative_to(ROOT)}: {exc}")
            continue
        for key in REQUIRED_FRONTMATTER_KEYS:
            if not fm.get(key):
                errors.append(f"{skill_file.relative_to(ROOT)} missing frontmatter key '{key}'")
        if fm.get("name") and fm["name"] != skill_name:
            errors.append(
                f"{skill_file.relative_to(ROOT)} frontmatter name '{fm['name']}' != folder '{skill_name}'"
            )

    # 3. PR template and Dependabot config
    for rel in (".github/PULL_REQUEST_TEMPLATE.md", ".github/dependabot.yml"):
        p = ROOT / rel
        if not p.is_file() or not p.read_text(encoding="utf-8").strip():
            errors.append(f"Missing or empty {rel}")

    # 4. PR quality gate workflow (live or staged under docs/workflows/)
    wf_candidates = [
        ROOT / ".github" / "workflows" / "pr-quality-gate.yml",
        ROOT / "docs" / "workflows" / "pr-quality-gate.yml",
    ]
    existing_wfs = [p for p in wf_candidates if p.is_file()]
    if not existing_wfs:
        errors.append(
            "Missing PR quality gate workflow (.github/workflows/pr-quality-gate.yml or docs/workflows/pr-quality-gate.yml)"
        )
    else:
        for wf in existing_wfs:
            check_workflow_yaml(wf, errors)

    # 5. Lightweight secret-leak scan
    for path in iter_repo_text_files():
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if len(text) > 2_000_000:
            continue
        for label, pat in SECRET_PATTERNS:
            if pat.search(text):
                errors.append(f"Potential secret ({label}) detected in {path.relative_to(ROOT)}")

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    print("VALIDATE_AGENT_WORKFLOW_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
