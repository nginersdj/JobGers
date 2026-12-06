#!/usr/bin/env python3
"""Verify installed Python packages conform to the Jobgers SPDX licence allow-list (SEC-008)."""

from __future__ import annotations

import argparse
import re
import sys
from importlib import metadata
from pathlib import Path

ALLOWED_SPDX_LICENCES: frozenset[str] = frozenset(
    {
        "MIT",
        "Apache-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "ISC",
        "MPL-2.0",
        "PSF-2.0",
        "Public Domain",
    }
)
FORBIDDEN_RE = re.compile(r"\b(AGPL|LGPL|GPL|SSPL|BUSL|EUPL)\b", re.IGNORECASE)

CANONICAL_MAP: dict[str, str] = {
    "mit": "MIT",
    "mit license": "MIT",
    "expat": "MIT",
    "apache-2.0": "Apache-2.0",
    "apache 2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0",
    "bsd-2-clause": "BSD-2-Clause",
    "bsd 2-clause": "BSD-2-Clause",
    "bsd-3-clause": "BSD-3-Clause",
    "bsd 3-clause": "BSD-3-Clause",
    "bsd license": "BSD-3-Clause",
    "bsd": "BSD-3-Clause",
    "isc": "ISC",
    "isc license": "ISC",
    "isc license (iscl)": "ISC",
    "mpl-2.0": "MPL-2.0",
    "mpl 2.0": "MPL-2.0",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "mozilla public license 2.0": "MPL-2.0",
    "psf-2.0": "PSF-2.0",
    "python software foundation license": "PSF-2.0",
    "public domain": "Public Domain",
}

CLASSIFIER_MAP: dict[str, str] = {
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: BSD License": "BSD-3-Clause",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: Public Domain": "Public Domain",
}


def _strip_outer_parens(expr: str) -> str:
    text = expr.strip()
    while text.startswith("(") and text.endswith(")"):
        depth, balanced = 0, True
        for idx, ch in enumerate(text):
            depth += (ch == "(") - (ch == ")")
            if depth == 0 and idx < len(text) - 1:
                balanced = False
                break
        if not balanced or depth != 0:
            break
        text = text[1:-1].strip()
    return text


def _split_top_level(expr: str, operator: str) -> list[str]:
    parts: list[str] = []
    depth, start, idx = 0, 0, 0
    token, upper = f" {operator} ", expr.upper()
    while idx < len(expr):
        ch = expr[idx]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and upper[idx : idx + len(token)] == token:
            parts.append(expr[start:idx].strip())
            idx += len(token)
            start = idx
            continue
        idx += 1
    parts.append(expr[start:].strip())
    return parts


def is_licence_allowed(expression: str) -> bool:
    """Return True iff the licence string or SPDX expression satisfies the allow-list."""
    cleaned = _strip_outer_parens(expression)
    if not cleaned or cleaned.upper() in {"UNKNOWN", "NONE"}:
        return False

    or_branches = _split_top_level(cleaned, "OR")
    if len(or_branches) > 1:
        return any(is_licence_allowed(branch) for branch in or_branches)

    and_branches = _split_top_level(cleaned, "AND")
    if len(and_branches) > 1:
        return all(is_licence_allowed(branch) for branch in and_branches)

    if FORBIDDEN_RE.search(cleaned):
        return False
    first_line = cleaned.splitlines()[0].strip().lower()
    canonical = CANONICAL_MAP.get(cleaned.lower()) or CANONICAL_MAP.get(first_line)
    return canonical in ALLOWED_SPDX_LICENCES


def extract_distribution_licence(dist: metadata.Distribution) -> str:
    """Extract the most authoritative licence string from distribution metadata."""
    meta = dist.metadata
    if (expr := meta.get("License-Expression")) and expr.strip():
        return expr.strip()

    mapped: list[str] = []
    for clf in meta.get_all("Classifier") or []:
        if clf in CLASSIFIER_MAP:
            mapped.append(CLASSIFIER_MAP[clf])
        elif clf.startswith("License ::") and FORBIDDEN_RE.search(clf):
            return clf
    if mapped:
        return " OR ".join(dict.fromkeys(mapped))

    if (lic := meta.get("License")) and lic.strip() and lic.strip().upper() != "UNKNOWN":
        return lic.strip()
    return "UNKNOWN"


def _discover_project_site_packages() -> list[str] | None:
    """Locate the project .venv site-packages when invoked from a system Python."""
    if sys.prefix != sys.base_prefix:
        return None
    venv = Path(__file__).resolve().parent.parent / ".venv"
    if not venv.is_dir():
        return None
    paths = sorted(
        str(p)
        for p in (*venv.glob("lib/python*/site-packages"), *venv.glob("Lib/site-packages"))
        if p.is_dir()
    )
    return paths or None


def check_installed_distributions(search_paths: list[str] | None = None) -> list[tuple[str, str]]:
    """Return (package_name, licence) pairs that violate the SPDX allow-list."""
    paths = search_paths if search_paths is not None else _discover_project_site_packages()
    dists = metadata.distributions(path=paths) if paths else metadata.distributions()
    violations: list[tuple[str, str]] = []
    seen: set[str] = set()
    for dist in sorted(dists, key=lambda d: (d.metadata.get("Name") or "").lower()):
        name = dist.metadata.get("Name") or "<unknown>"
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        lic = extract_distribution_licence(dist)
        if not is_licence_allowed(lic):
            violations.append((name, lic.splitlines()[0][:80]))
    return violations


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(
        prog="check_licences.py",
        description="Enforce the Jobgers SPDX licence allow-list (Tech PRD §6, SEC-008).",
    )
    parser.add_argument(
        "--check-licence",
        action="append",
        dest="licences",
        metavar="SPDX",
        help="Validate a specific SPDX licence expression and exit non-zero if disallowed.",
    )
    args = parser.parse_args(argv)

    if args.licences:
        bad = [lic for lic in args.licences if not is_licence_allowed(lic)]
        for lic in bad:
            print(f"DISALLOWED licence: {lic}", file=sys.stderr)
        if bad:
            return 1
        for lic in args.licences:
            print(f"ALLOWED licence: {lic}")
        return 0

    violations = check_installed_distributions()
    if violations:
        print("Licence allow-list violations detected (SEC-008):", file=sys.stderr)
        for name, lic in violations:
            print(f"  - {name}: {lic}", file=sys.stderr)
        return 1
    print("All installed Python distributions satisfy the Jobgers SPDX licence allow-list.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
