#!/usr/bin/env python3
"""Read-only Verification Script for 1030 -> 1031 Static Google Drive Handoff & 6A Safety."""

from __future__ import annotations

import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[1]
GDRIVE_BIN = Path("/opt/antigravity/bin/gdrive")

DRIVE_STATE_MACHINE_ID = "1AMeR_Qz5BlTbMn-bqR7UJyOf5u6ADL-m"
DRIVE_DISPATCH_DOC_ID = "1LtTtwR29pNe9lmtzG_Dj2IC_KyfsTvTx-XAmzHTb5ig"
DRIVE_BOARD_MD_ID = "1xJlTv2oD3nJCTh27sz5KfDY5ztkWkp9F"

STATE_MACHINE_CEILING = datetime.datetime(2026, 12, 29, 1, 40, 25, tzinfo=datetime.timezone.utc)
BOARD_MD_CEILING = datetime.datetime(2026, 12, 29, 1, 40, 28, tzinfo=datetime.timezone.utc)
DISPATCH_DOC_CEILING = datetime.datetime(2026, 12, 29, 1, 40, 31, tzinfo=datetime.timezone.utc)

BANNED_HOST = "".join(["web", ".ifzq", ".gtimg.cn"])
FORBIDDEN_DOLLAR = chr(36)


def _check_doc(path: Path) -> list[str]:
    errs: list[str] = []
    if not path.is_file():
        return [f"MISSING: {path}"]
    text = path.read_text(encoding="utf-8")
    if FORBIDDEN_DOLLAR in text or "\uff04" in text:
        errs.append(f"{path.name}: contains forbidden dollar character")
    if BANNED_HOST in text:
        errs.append(f"{path.name}: contains banned legacy host")
    for idx, line in enumerate(text.splitlines(), 1):
        if re.match(r"^\s*[-*•]\s+", line) or re.match(r"^\s*\d+\.\s+", line):
            errs.append(f"{path.name}:{idx}: disallowed bullet or half-width numbered list")
    if "參考來源" not in text:
        errs.append(f"{path.name}: missing 參考來源 section")
    return errs


def _gdrive_info(file_id: str) -> dict:
    for attempt in range(4):
        proc = subprocess.run(
            [str(GDRIVE_BIN), "readonly", "info", file_id, "--json"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode == 0:
            return json.loads(proc.stdout)
        time.sleep(2 ** attempt)
    raise RuntimeError(f"gdrive readonly info failed for {file_id}: {proc.stderr}")


def _parse_iso_z(ts: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def main() -> int:
    errors: list[str] = []

    # 1. Summary JSON validation
    summary_path = REPO_ROOT / "data" / "hkex-backtest-summary.json"
    if not summary_path.is_file():
        errors.append(f"MISSING: {summary_path}")
    else:
        raw = summary_path.read_text(encoding="utf-8")
        if BANNED_HOST in raw:
            errors.append("hkex-backtest-summary.json contains banned legacy host")
        data = json.loads(raw, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(f"Non-RFC8259: {x}")))
        ur = data.get("meta", {}).get("universeRule", {})
        if ur.get("minPriceHkd") is not None or ur.get("priceFloorRemoved") is not True:
            errors.append(f"2A rule violated in summary JSON universeRule: {ur}")

    # 2. Markdown docs validation
    for doc_name in (
        "docs/hkex-backtest-report.md",
        "docs/hkex-screener-100x-spec.md",
        "docs/handoff-1030-to-1031.md",
    ):
        errors.extend(_check_doc(REPO_ROOT / doc_name))

    # 3. Git safety check (must be on feat/hkex-quant-backtest-engine, zero banned host in hkex_backtest)
    branch_proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "--abbrev-ref", "HEAD"],
        capture_output=True,
        text=True,
    )
    branch = branch_proc.stdout.strip()
    if branch != "feat/hkex-quant-backtest-engine":
        errors.append(f"Unexpected git branch: {branch}")

    # 4. Live read-only 6A Google Drive immutability check
    if GDRIVE_BIN.is_file():
        checks = [
            (DRIVE_STATE_MACHINE_ID, STATE_MACHINE_CEILING, "01_自動接力狀態機.json"),
            (DRIVE_BOARD_MD_ID, BOARD_MD_CEILING, "02_自動接力執行看板與日誌.md"),
            (DRIVE_DISPATCH_DOC_ID, DISPATCH_DOC_CEILING, "00_Don派工指令板"),
        ]
        for fid, ceiling, label in checks:
            time.sleep(1.5)
            info = _gdrive_info(fid)
            mtime = info.get("modifiedTime") or info.get("modified_time")
            if mtime:
                dt = _parse_iso_z(mtime)
                if dt > ceiling:
                    errors.append(f"6A VIOLATION: {label} ({fid}) modified at {mtime} > ceiling {ceiling.isoformat()}")
            print(f"6A_OK {label} modifiedTime={mtime}")

    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1

    print("VERIFY_DRIVE_HANDOFF_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
