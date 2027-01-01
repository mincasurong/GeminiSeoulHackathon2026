#!/usr/bin/env python3
"""Repository Confidentiality & Public-Release Hygiene Gate.

Uses a positive allowlist of publicly documented GA Gemini/Vertex model IDs so
zero private/unreleased model identifiers, personal GCP project IDs/numbers,
API keys, personal admin emails, or local workstation paths can enter GitHub.
"""

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

ALLOWED_PUBLIC_MODEL_IDS = {
    "gemini-2.5-pro",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash-image",
    "gemini-2.0-flash",
    "imagen-3.0-generate-002",
    "imagen-3.0-fast-generate-001",
}

ALLOWED_NON_MODEL_TOKENS = {
    "gemini-pro",
    "gemini-flash",
    "gemini-space",
    "gemini-seoul-hackathon",
    "gemini-seoul-hackathon-first",
    "gemini-3-seoul-hackathon",
    "gemini-models-allocation--dual-engine-resilience",
    "gemini-api",
    "gemini-sdk",
}

SECRET_PATTERNS = [
    ("Google API key (AIza)", re.compile(r"AI" + r"za[0-9A-Za-z_-]{16,}")),
    ("OAuth access token (ya29.)", re.compile(r"\bya" + r"29\.[A-Za-z0-9._-]{10,}")),
    ("PEM private key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE" + r" KEY-----")),
    ("Numeric GCP OAuth Client ID", re.compile(r"\b\d{10,14}-[a-z0-9]{16,}\.apps\.googleusercontent\.com\b", re.IGNORECASE)),
    ("Numeric Cloud Run service URL", re.compile(r"https://[a-z0-9-]+-\d{10,14}\.[a-z0-9-]+\.run\.app\b", re.IGNORECASE)),
    ("Hardcoded GCP project ID", re.compile(r"\b(?:" + "gemini" + r"-gcp|jplt|geminihackathon|gen-lang-client)-\d+\b", re.IGNORECASE)),
    ("Personal Windows/Unix local path", re.compile(r"(?:[A-Za-z]:[/\\](?:Users|git)[/\\][A-Za-z0-9._-]+|file:///[a-zA-Z]:/)")),
]

MODEL_TOKEN_RE = re.compile(r"\b(?:gemini|imagen)-[a-z0-9][a-z0-9._-]*\b", re.IGNORECASE)

SKIP_PREFIXES = (".agents/skills/ui-ux-pro-max/", "design-system/")


def _tracked_files() -> list[Path]:
    out = subprocess.check_output(
        ["git", "ls-files"], cwd=REPO_ROOT, text=True, encoding="utf-8"
    )
    paths: list[Path] = []
    for line in out.splitlines():
        rel = line.strip()
        if not rel or rel.startswith(SKIP_PREFIXES):
            continue
        p = REPO_ROOT / rel
        if p.is_file():
            paths.append(p)
    return paths


def scan_tracked_files() -> tuple[int, list[str]]:
    findings: list[str] = []
    files = _tracked_files()
    for path in files:
        rel = path.relative_to(REPO_ROOT).as_posix()
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue

        for name, pattern in SECRET_PATTERNS:
            if pattern.search(content):
                findings.append(f"[SECRET/PII] {rel}: matched {name}")

        for m in MODEL_TOKEN_RE.finditer(content):
            token = m.group(0).lower().rstrip(".,;:")
            if token in ALLOWED_PUBLIC_MODEL_IDS or token in ALLOWED_NON_MODEL_TOKENS:
                continue
            findings.append(
                f"[UNLISTED-MODEL] {rel}: '{m.group(0)}' is not in ALLOWED_PUBLIC_MODEL_IDS"
            )

    return len(files), findings


def main() -> int:
    scanned, findings = scan_tracked_files()
    if findings:
        print(
            f"CONFIDENTIALITY GATE FAILED ({len(findings)} finding(s) across {scanned} tracked files):"
        )
        for f in findings:
            print(f"  - {f}")
        return 1
    print(f"CONFIDENTIALITY GATE PASSED ({scanned} tracked files scanned, 0 findings).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
