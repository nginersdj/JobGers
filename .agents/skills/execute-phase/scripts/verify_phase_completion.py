#!/usr/bin/env python3
"""Deterministic Phase Execution & Completion Verifier (Python 3 stdlib-only).

Checks a single Implementation Phase PRD (NN-{word1}-{word2}.md) and the local
working tree for:
  1. Valid YAML frontmatter and prerequisite (depends_on) completion in 00-phase-index.md.
  2. Strict owns_paths / forbidden_paths boundary discipline via git status.
  3. Basic code hygiene on changed files (merge markers, debuggers, TODO/NotImplemented stubs).
  4. §7.1 test naming presence in changed test files.
  5. (--mode post-completion) §6 & §7.3 checkboxes ticked, §9.1 evidence filled,
     frontmatter marked completed, and 00-phase-index.md row synced.

Exit codes:
  0 = PASS (0 errors; warnings may be present)
  1 = FAIL (1+ errors)
  2 = Usage / file-not-found error
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Lightweight YAML frontmatter parser (stdlib-only, handles scalars & lists)
# ---------------------------------------------------------------------------

def parse_frontmatter(text: str) -> Tuple[Dict[str, object], str]:
    """Parse leading YAML frontmatter delimited by --- lines."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text

    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}, text

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :])
    data: Dict[str, object] = {}
    current_list_key: Optional[str] = None

    for raw in fm_lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_list_key is not None:
            val = _clean_scalar(stripped[2:])
            lst = data.setdefault(current_list_key, [])
            if isinstance(lst, list):
                lst.append(val)
            continue

        current_list_key = None
        if ":" not in raw:
            continue
        key, rest = raw.split(":", 1)
        key = key.strip()
        val_str = _strip_inline_comment(rest).strip()
        if val_str == "":
            data[key] = []
            current_list_key = key
        elif val_str.startswith("[") and val_str.endswith("]"):
            inner = val_str[1:-1].strip()
            if not inner:
                data[key] = []
            else:
                data[key] = [_clean_scalar(item) for item in inner.split(",") if item.strip()]
        else:
            data[key] = _clean_scalar(val_str)

    return data, body


def _strip_inline_comment(val: str) -> str:
    in_single = False
    in_double = False
    for i, ch in enumerate(val):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            return val[:i]
    return val


def _clean_scalar(val: str) -> str:
    s = _strip_inline_comment(val).strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        return s[1:-1]
    return s


# ---------------------------------------------------------------------------
# Path matching helpers
# ---------------------------------------------------------------------------

def normalize_pattern(p: str) -> str:
    p = p.strip().replace("\\", "/")
    if p.startswith("./"):
        p = p[2:]
    return p


def path_matches_rule(rel_path: str, rule: str) -> bool:
    """Check whether a repo-relative path matches an owns_paths or forbidden_paths rule."""
    rp = normalize_pattern(rel_path)
    pat = normalize_pattern(rule)
    if not pat:
        return False

    # Wildcard glob
    if any(ch in pat for ch in ("*", "?", "[")):
        if fnmatch.fnmatch(rp, pat):
            return True
        if pat.endswith("/**") and (rp == pat[:-3] or rp.startswith(pat[:-2])):
            return True
        return False

    # Directory prefix or exact file match
    pat_no_slash = pat.rstrip("/")
    if rp == pat_no_slash:
        return True
    if rp.startswith(pat_no_slash + "/"):
        return True
    return False


# ---------------------------------------------------------------------------
# Git working tree inspection
# ---------------------------------------------------------------------------

def get_git_root(start_dir: Path) -> Optional[Path]:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(start_dir),
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return Path(res.stdout.strip())
    except OSError:
        pass
    return None


def get_changed_files(repo_root: Path) -> Tuple[List[str], Optional[str]]:
    """Return list of repo-relative modified/added/untracked file paths."""
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain", "-uall"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            return [], f"git status failed: {res.stderr.strip()}"
    except OSError as exc:
        return [], f"git not available: {exc}"

    files: List[str] = []
    for line in res.stdout.splitlines():
        if len(line) < 4:
            continue
        path_part = line[3:].strip()
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1].strip()
        if path_part.startswith('"') and path_part.endswith('"'):
            path_part = path_part[1:-1]
        files.append(normalize_pattern(path_part))
    return files, None


# ---------------------------------------------------------------------------
# Markdown section extraction
# ---------------------------------------------------------------------------

def extract_section(body: str, heading_regex: str) -> str:
    """Extract markdown section starting at heading_regex until the next heading of same/higher level."""
    lines = body.splitlines()
    start_idx = None
    start_level = 1
    pattern = re.compile(heading_regex, re.IGNORECASE)

    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m and pattern.search(m.group(2)):
            start_idx = i
            start_level = len(m.group(1))
            break

    if start_idx is None:
        return ""

    out = [lines[start_idx]]
    for line in lines[start_idx + 1 :]:
        m = re.match(r"^(#{1,6})\s+", line)
        if m and len(m.group(1)) <= start_level:
            break
        out.append(line)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Hygiene checks on changed files
# ---------------------------------------------------------------------------

HYGIENE_PATTERNS = [
    (re.compile(r"^(<{7}|={7}|>{7})\s?", re.MULTILINE), "Unresolved git merge conflict marker"),
    (re.compile(r"\bbreakpoint\s*\(\s*\)"), "Leftover Python breakpoint()"),
    (re.compile(r"\bpdb\.set_trace\s*\(\s*\)"), "Leftover pdb.set_trace()"),
    (re.compile(r"^\s*debugger\s*;?\s*$", re.MULTILINE), "Leftover JS/TS debugger statement"),
]

STUB_PATTERNS = [
    (re.compile(r"\braise\s+NotImplementedError\b"), "NotImplementedError stub"),
    (re.compile(r"\b(TODO|FIXME|XXX)\b"), "Unresolved TODO/FIXME marker"),
]

CODE_EXTENSIONS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".kt", ".cs", ".rb", ".php", ".sql"
}


def scan_file_hygiene(abs_path: Path, rel_path: str) -> Tuple[List[str], List[str]]:
    """Return (errors, warnings) for basic code hygiene in a changed file."""
    errors: List[str] = []
    warnings: List[str] = []
    if not abs_path.is_file() or abs_path.suffix.lower() not in CODE_EXTENSIONS:
        return errors, warnings

    try:
        content = abs_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return errors, warnings

    for regex, label in HYGIENE_PATTERNS:
        if regex.search(content):
            errors.append(f"Hygiene violation in `{rel_path}`: {label}")

    for regex, label in STUB_PATTERNS:
        if regex.search(content):
            warnings.append(f"Potential stub/placeholder in `{rel_path}`: {label}")

    return errors, warnings


# ---------------------------------------------------------------------------
# Index file prerequisite & sync checks
# ---------------------------------------------------------------------------

def parse_index_statuses(index_text: str) -> Dict[str, str]:
    """Parse phase_id -> status from markdown tracker table in 00-phase-index.md."""
    statuses: Dict[str, str] = {}
    for line in index_text.splitlines():
        if "|" not in line:
            continue
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if not cells:
            continue
        m = re.match(r"^(PH-\d+)$", cells[0])
        if not m:
            continue
        phase_id = m.group(1)
        for cell in cells[1:]:
            low = cell.lower()
            if low in {"pending", "in_progress", "blocked", "completed"}:
                statuses[phase_id] = low
                break
    return statuses


# ---------------------------------------------------------------------------
# Main verification routine
# ---------------------------------------------------------------------------

def verify_phase(
    phase_path: Path,
    mode: str,
    repo_root_arg: Optional[Path],
    allow_empty_diff: bool,
) -> Tuple[List[str], List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    info: List[str] = []

    if not phase_path.is_file():
        errors.append(f"Phase file not found: {phase_path}")
        return errors, warnings, info

    text = phase_path.read_text(encoding="utf-8")
    fm, body = parse_frontmatter(text)
    if not fm:
        errors.append("Missing or malformed YAML frontmatter in phase file.")
        return errors, warnings, info

    phase_id = str(fm.get("phase_id", "")).strip()
    status = str(fm.get("status", "")).strip().lower()
    owns_paths = [str(p) for p in fm.get("owns_paths", []) if str(p).strip()] if isinstance(fm.get("owns_paths"), list) else []
    forbidden_paths = [str(p) for p in fm.get("forbidden_paths", []) if str(p).strip()] if isinstance(fm.get("forbidden_paths"), list) else []
    depends_on = [str(d) for d in fm.get("depends_on", []) if str(d).strip()] if isinstance(fm.get("depends_on"), list) else []

    if not phase_id:
        errors.append("Frontmatter missing required `phase_id`.")
    if not owns_paths:
        errors.append("Frontmatter `owns_paths` is empty.")

    info.append(f"Phase: {phase_id or phase_path.name} | Status: {status or '<missing>'} | Mode: {mode}")

    # 1. Check sibling 00-phase-index.md & prerequisites
    index_path = phase_path.parent / "00-phase-index.md"
    index_statuses: Dict[str, str] = {}
    if not index_path.is_file():
        warnings.append(f"Sibling index file not found at {index_path}.")
    else:
        index_statuses = parse_index_statuses(index_path.read_text(encoding="utf-8"))
        for dep in depends_on:
            dep_status = index_statuses.get(dep)
            if dep_status != "completed":
                errors.append(
                    f"Prerequisite `{dep}` is not `completed` in 00-phase-index.md (found: `{dep_status or 'missing'}`)."
                )

    # 2. Check git working tree boundaries & hygiene
    repo_root = repo_root_arg or get_git_root(phase_path.parent)
    if repo_root is None:
        warnings.append("Not inside a git repository; skipped git boundary diff check.")
    else:
        changed_files, git_err = get_changed_files(repo_root)
        if git_err:
            warnings.append(git_err)
        else:
            try:
                phase_rel = normalize_pattern(str(phase_path.resolve().relative_to(repo_root.resolve())))
            except ValueError:
                phase_rel = ""
            try:
                index_rel = normalize_pattern(str(index_path.resolve().relative_to(repo_root.resolve())))
            except ValueError:
                index_rel = ""

            orchestrator_docs = {p for p in (phase_rel, index_rel) if p}
            impl_files: List[str] = []
            test_files: List[str] = []

            for rel in changed_files:
                if rel in orchestrator_docs:
                    continue
                if any(path_matches_rule(rel, frule) for frule in forbidden_paths):
                    errors.append(f"Boundary violation: `{rel}` matches `forbidden_paths`.")
                    continue
                if owns_paths and not any(path_matches_rule(rel, orule) for orule in owns_paths):
                    errors.append(f"Boundary violation: `{rel}` is outside `owns_paths` ({owns_paths}).")
                    continue

                impl_files.append(rel)
                if "/tests/" in f"/{rel}" or Path(rel).name.startswith("test_") or ".test." in rel or ".spec." in rel:
                    test_files.append(rel)

                f_errs, f_warns = scan_file_hygiene(repo_root / rel, rel)
                errors.extend(f_errs)
                warnings.extend(f_warns)

            info.append(f"Changed files within owns_paths: {len(impl_files)} (test files: {len(test_files)})")
            if not impl_files and not allow_empty_diff:
                warnings.append("No modified/untracked implementation files detected in git working tree.")

            # Check §7.1 test_<PRD_ID>_ naming hint if test files exist
            sec7 = extract_section(body, r"^7\.\s+Verification")
            if "test_<PRD_ID>" in sec7 and test_files:
                id_pattern = re.compile(r"\btest_(FR|BR|NFR|EC|JRN|SM|API|EVT|PORT|SEC)_[A-Za-z0-9_]+")
                found_named = False
                for tf in test_files:
                    tf_path = repo_root / tf
                    if tf_path.is_file() and id_pattern.search(tf_path.read_text(encoding="utf-8", errors="ignore")):
                        found_named = True
                        break
                if not found_named:
                    warnings.append(
                        "Phase §7 mentions `test_<PRD_ID>_<behaviour>` naming, but no matching test function name was detected in changed test files."
                    )

    # 3. Post-completion strict §8 checks
    if mode == "post-completion":
        if status != "completed":
            errors.append(f"Post-completion requires frontmatter `status: completed` (found: `{status}`).")
        for req_field in ("completed_at", "completed_by", "evidence_commit"):
            val = str(fm.get(req_field, "")).strip()
            if not val or val.startswith("<"):
                errors.append(f"Post-completion requires non-empty frontmatter `{req_field}`.")

        sec6 = extract_section(body, r"^6\.\s+Step-by-Step")
        unchecked_s6 = re.findall(r"^\s*-\s+\[\s\]\s+(.+)$", sec6, re.MULTILINE)
        if unchecked_s6:
            errors.append(f"§6 has {len(unchecked_s6)} unchecked subtask(s), e.g.: {unchecked_s6[0]}")

        sec73 = extract_section(body, r"^7\.3\s+Phase Completion Contract")
        unchecked_s73 = re.findall(r"^\s*-\s+\[\s\]\s+(.+)$", sec73, re.MULTILINE)
        if unchecked_s73:
            errors.append(f"§7.3 Completion Contract has {len(unchecked_s73)} unchecked item(s), e.g.: {unchecked_s73[0]}")

        sec91 = extract_section(body, r"^9\.1\s+Verification Evidence")
        if not sec91:
            errors.append("Missing §9.1 Verification Evidence section.")
        else:
            for placeholder in ("<pending>", "<command>", "<list>"):
                if placeholder in sec91:
                    errors.append(f"§9.1 Verification Evidence still contains placeholder `{placeholder}`.")

        if phase_id and index_statuses:
            idx_status = index_statuses.get(phase_id)
            if idx_status != "completed":
                errors.append(
                    f"00-phase-index.md tracker row for `{phase_id}` is `{idx_status or 'missing'}` (expected `completed`)."
                )

    return errors, warnings, info


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic boundary, hygiene, and §8 completion verifier for Implementation Phase PRDs."
    )
    parser.add_argument("phase_file", help="Path to the target NN-{word1}-{word2}.md phase file.")
    parser.add_argument(
        "--mode",
        choices=["pre-completion", "post-completion"],
        default="pre-completion",
        help="pre-completion (for QC gate before §8 updates) or post-completion (after §8 updates).",
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help="Optional explicit git repository root path (defaults to git rev-parse --show-toplevel).",
    )
    parser.add_argument(
        "--allow-empty-diff",
        action="store_true",
        help="Suppress warning when no implementation files are modified in git status.",
    )
    args = parser.parse_args(argv)

    phase_path = Path(args.phase_file)
    repo_root = Path(args.repo_root) if args.repo_root else None

    if not phase_path.exists():
        print(f"ERROR: Phase file does not exist: {phase_path}", file=sys.stderr)
        return 2

    errors, warnings, info = verify_phase(phase_path, args.mode, repo_root, args.allow_empty_diff)

    print("=== Phase Execution Mechanical Verification ===")
    for line in info:
        print(f"[INFO] {line}")
    for w in warnings:
        print(f"[WARN] {w}")
    for e in errors:
        print(f"[FAIL] {e}")

    print(f"Summary: {len(errors)} error(s), {len(warnings)} warning(s)")
    if errors:
        print("VERDICT: FAIL")
        return 1
    print("VERDICT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
