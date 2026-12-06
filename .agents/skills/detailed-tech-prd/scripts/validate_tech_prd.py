#!/usr/bin/env python3
"""
Automated validator for Detailed Technical PRDs following documents/PRD-Tech/PRD-Tech-template.md.

Checks all mechanically verifiable items of §23 Validation Checklist and cross-checks
traceability against an upstream Non-Tech PRD (created by detailed-prd) using only the
Python 3 standard library.

Usage:
    python3 .agents/skills/detailed-tech-prd/scripts/validate_tech_prd.py <path-to-tech-prd.md> [--prd <path-to-non-tech-prd.md>]
"""

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

HIDDEN_UNKNOWN_PATTERNS = [
    r"\bTBD\b",
    r"\bTODO\b",
    r"\?\?\?",
    r"\bto be decided\b",
    r"\bto be determined\b",
    r"<…>",
    r"<\.\.\.>",
    r"<N>",
]

UNPINNED_VERSION_PATTERNS = [
    r"^latest$",
    r"^tbd$",
    r"^todo$",
    r"^\^",
    r"^~",
    r"^\*$",
    r"\.x\b",
]


def split_frontmatter(text: str) -> Tuple[str, str]:
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.DOTALL)
    if not match:
        return "", text
    return match.group(1), match.group(2)


def parse_frontmatter_scalar(fm: str, key: str) -> str:
    m = re.search(rf"^\s*{re.escape(key)}\s*:\s*[\"']?([^\"'#\n]+)[\"']?", fm, re.MULTILINE)
    return m.group(1).strip() if m else ""


def parse_nested_int_block(fm: str, block_name: str) -> Dict[str, int]:
    result: Dict[str, int] = {}
    lines = fm.splitlines()
    in_block = False
    block_indent = -1
    for line in lines:
        if not in_block:
            m = re.match(rf"^(\s*){re.escape(block_name)}\s*:\s*(?:#.*)?$", line)
            if m:
                in_block = True
                block_indent = len(m.group(1))
            continue
        if not line.strip() or line.strip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent <= block_indent:
            in_block = False
            continue
        m = re.match(r"^\s+([a-z_]+)\s*:\s*(\d+)", line)
        if m:
            result[m.group(1)] = int(m.group(2))
    return result


def extract_sections(body: str) -> Dict[int, str]:
    """Split body by top-level numbered headings '# N. ...'."""
    sections: Dict[int, str] = {}
    matches = list(re.finditer(r"^#\s+(\d+)\.\s+.*$", body, re.MULTILINE))
    for i, m in enumerate(matches):
        sec_num = int(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        sections[sec_num] = body[start:end]
    return sections


def extract_subsection(section_text: str, sub_prefix: str) -> str:
    pattern = rf"^##\s+{re.escape(sub_prefix)}\b.*$"
    m = re.search(pattern, section_text, re.MULTILINE)
    if not m:
        return ""
    start = m.end()
    next_m = re.search(r"^##\s+", section_text[start:], re.MULTILINE)
    end = start + next_m.start() if next_m else len(section_text)
    return section_text[start:end]


def is_placeholder(val: str) -> bool:
    v = val.strip()
    if not v or v in {"-", "—", "…", "..."}:
        return True
    if re.fullmatch(r"<[^>]+>", v):
        return True
    return False


def is_na(val: str) -> bool:
    return bool(re.match(r"^n/?a\b", val.strip(), re.IGNORECASE))


def parse_markdown_table(text: str) -> List[List[str]]:
    rows: List[List[str]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|") or not s.endswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r":?-+:?", c.replace(" ", "")) for c in cells):
            continue
        rows.append(cells)
    return rows


def strip_code_fences(text: str) -> str:
    return re.sub(r"```.*?```", "", text, flags=re.DOTALL)


def extract_upstream_prd_ids(prd_path: Path) -> Dict[str, Set[str]]:
    text = prd_path.read_text(encoding="utf-8")
    _, body = split_frontmatter(text)
    sections = extract_sections(body)
    sec4 = sections.get(4, "")
    sec5 = sections.get(5, "")
    sec6 = sections.get(6, "")
    sec8 = sections.get(8, "")

    journeys = set(re.findall(r"^##\s+(JRN-\d+)\s*:", sec4, re.MULTILINE))

    must_should_frs: Set[str] = set()
    fr_matches = list(re.finditer(r"^##\s+(FR-\d+)\s*:.*$", sec5, re.MULTILINE))
    for i, m in enumerate(fr_matches):
        fr_id = m.group(1)
        start = m.end()
        end = fr_matches[i + 1].start() if i + 1 < len(fr_matches) else len(sec5)
        fr_body = sec5[start:end]
        prio_m = re.search(r"\*\*Priority:\*\*\s*`?(must|should|could|wont)`?", fr_body, re.IGNORECASE)
        if not prio_m or prio_m.group(1).lower() in {"must", "should"}:
            must_should_frs.add(fr_id)

    br_table = parse_markdown_table(sec6)
    brs = {r[0] for r in br_table[1:] if r and re.match(r"^BR-\d+$", r[0])} if len(br_table) > 1 else set()

    nfr_table = parse_markdown_table(sec8)
    nfrs = {r[0] for r in nfr_table[1:] if r and re.match(r"^NFR-\d+$", r[0])} if len(nfr_table) > 1 else set()

    return {
        "journeys": journeys,
        "must_should_frs": must_should_frs,
        "brs": brs,
        "nfrs": nfrs,
    }


def resolve_upstream_prd(tech_prd_path: Path, fm: str, explicit_prd: Optional[str]) -> Optional[Path]:
    if explicit_prd:
        p = Path(explicit_prd)
        return p if p.is_file() else None
    prd_file = parse_frontmatter_scalar(fm, "prd_file")
    if not prd_file:
        return None
    candidates = [
        Path(prd_file),
        tech_prd_path.parent / prd_file,
        tech_prd_path.parent.parent / "PRD-Non-Tech" / Path(prd_file).name,
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def validate_tech_prd(
    path: Path, prd_path: Optional[Path]
) -> Tuple[int, List[Tuple[int, str, bool, List[str]]], List[str]]:
    text = path.read_text(encoding="utf-8")
    fm, body = split_frontmatter(text)
    sections = extract_sections(body)
    results: List[Tuple[int, str, bool, List[str]]] = []
    hints: List[str] = []

    sec0 = sections.get(0, "")
    sec1 = sections.get(1, "")
    sec2 = sections.get(2, "")
    sec3 = sections.get(3, "")
    sec4 = sections.get(4, "")
    sec5 = sections.get(5, "")
    sec6 = sections.get(6, "")
    sec7 = sections.get(7, "")
    sec8 = sections.get(8, "")
    sec9 = sections.get(9, "")
    sec10 = sections.get(10, "")
    sec11 = sections.get(11, "")
    sec12 = sections.get(12, "")
    sec14 = sections.get(14, "")
    sec15 = sections.get(15, "")
    sec16 = sections.get(16, "")
    sec17 = sections.get(17, "")
    sec18 = sections.get(18, "")
    sec19 = sections.get(19, "")
    sec20 = sections.get(20, "")
    sec21 = sections.get(21, "")

    upstream_ids = extract_upstream_prd_ids(prd_path) if prd_path else None
    if not prd_path:
        hints.append(
            "Upstream Non-Tech PRD not found/supplied; pass --prd <path> to enable cross-PRD FR/NFR/BR/JRN traceability checks."
        )

    # 1. Decision register (§2) has every category decided; undecided = 0
    issues1: List[str] = []
    dec_table = parse_markdown_table(sec2)
    dec_rows = [r for r in (dec_table[1:] if len(dec_table) > 1 else []) if r and re.match(r"^DEC-\d+$", r[0])]
    dec_ids = {r[0] for r in dec_rows}
    expected_decs = {f"DEC-{i:03d}" for i in range(1, 31)}
    missing_decs = sorted(expected_decs - dec_ids)
    if missing_decs:
        issues1.append(f"Missing decision register rows in §2: {', '.join(missing_decs)}.")
    decided_count = 0
    undecided_count = 0
    for row in dec_rows:
        dec_id = row[0]
        decision_txt = row[2] if len(row) > 2 else ""
        status_txt = row[4].strip().lower() if len(row) > 4 else ""
        if is_placeholder(decision_txt):
            issues1.append(f"{dec_id}: decision column is empty or placeholder.")
        if status_txt == "decided":
            decided_count += 1
        else:
            undecided_count += 1
            issues1.append(f"{dec_id}: status is '{status_txt or 'empty'}' (must be 'decided').")
    fm_dec_reg = parse_nested_int_block(fm, "decision_register")
    if fm_dec_reg.get("undecided") != 0:
        issues1.append(f"Frontmatter decision_register.undecided={fm_dec_reg.get('undecided')} (must be 0).")
    results.append((1, "Decision register (§2) has every category decided; undecided = 0", len(issues1) == 0, issues1))

    # 2. Every PRD gap resolved in §1.2 or sent back as Q-
    issues2: List[str] = []
    sub12 = extract_subsection(sec1, "1.2")
    gap_table = parse_markdown_table(sub12)
    if len(gap_table) <= 1:
        issues2.append("§1.2 PRD gaps table has no data rows.")
    else:
        for row in gap_table[1:]:
            if len(row) >= 3 and (is_placeholder(row[1]) or is_placeholder(row[2])):
                issues2.append(f"§1.2 row '{row[0]}' has empty/placeholder resolution or Decision/Q ID.")
    results.append((2, "Every PRD gap resolved in §1.2 or sent back as Q-", len(issues2) == 0, issues2))

    # 3. Every must/should FR, NFR, BR traced in §20
    issues3: List[str] = []
    trace_table = parse_markdown_table(sec20)
    if len(trace_table) <= 1:
        issues3.append("§20 Traceability matrix has no rows.")
    if upstream_ids:
        for fr in sorted(upstream_ids["must_should_frs"]):
            if not re.search(rf"\b{re.escape(fr)}\b", sec20):
                issues3.append(f"Upstream must/should {fr} is not traced in §20.")
        for nfr in sorted(upstream_ids["nfrs"]):
            if not re.search(rf"\b{re.escape(nfr)}\b", sec20):
                issues3.append(f"Upstream {nfr} is not traced in §20.")
            if not re.search(rf"\b{re.escape(nfr)}\b", sec14):
                hints.append(f"Upstream {nfr} is not listed in §14 Non-functional design.")
        for br in sorted(upstream_ids["brs"]):
            if not re.search(rf"\b{re.escape(br)}\b", sec20):
                issues3.append(f"Upstream {br} is not traced in §20.")
    results.append((3, "Every must/should FR, NFR, BR traced in §20", len(issues3) == 0, issues3))

    # 4. §4 granularity, boundary rules, scaling triggers, ADR-002
    issues4: List[str] = []
    adrs = sorted(set(re.findall(r"^##\s+(ADR-\d+)\s*:", sec3, re.MULTILINE)))
    if "ADR-001" not in adrs:
        issues4.append("ADR-001 (service decomposition) missing in §3.")
    if "ADR-002" not in adrs:
        issues4.append("ADR-002 (deployment topology) missing in §3.")
    sub43 = extract_subsection(sec4, "4.3")
    if "<N>" in sub43:
        issues4.append("§4.3 still contains '<N>' placeholder(s).")
    sub44 = extract_subsection(sec4, "4.4")
    if len(parse_markdown_table(sub44)) <= 1:
        issues4.append("§4.4 Independent-scaling triggers table is empty.")
    sub45 = extract_subsection(sec4, "4.5")
    if "<A/B/C>" in sub45:
        issues4.append("§4.5 Deployment topology still contains '<A/B/C>' placeholder.")
    results.append((4, "§4 granularity, boundary rules, scaling triggers, and ADR-002", len(issues4) == 0, issues4))

    # 5. Bundle-safety rules in §4.5 satisfied (mechanical check for unresolved placeholders)
    issues5: List[str] = []
    if "<local HTTP / gRPC / message bus>" in sub45:
        issues5.append("§4.5 still contains transport placeholder '<local HTTP / gRPC / message bus>'.")
    results.append((5, "§4.5 bundle-safety rules satisfied (verify semantically)", len(issues5) == 0, issues5))

    # 6. Every service has a complete §8 spec
    issues6: List[str] = []
    sub81 = extract_subsection(sec8, "8.1")
    cat_table = parse_markdown_table(sub81)
    cat_svcs = [r[0] for r in (cat_table[1:] if len(cat_table) > 1 else []) if r and re.match(r"^SVC-\d+$", r[0])]
    spec_svcs = sorted(set(re.findall(r"^##+\s+(?:8\.\d+\s+)?(SVC-\d+)\b", sec8, re.MULTILINE)))
    if not cat_svcs:
        issues6.append("No services (SVC-xxx) defined in §8.1 catalog.")
    for svc in cat_svcs:
        if svc not in spec_svcs:
            issues6.append(f"{svc} in §8.1 catalog is missing a dedicated spec heading in §8.")
    results.append((6, "Every service has a complete §8 spec", len(issues6) == 0, issues6))

    # 7. No shared datastores; single writer
    issues7: List[str] = []
    sub91 = extract_subsection(sec9, "9.1")
    db_table = parse_markdown_table(sub91)
    db_rows = [r for r in (db_table[1:] if len(db_table) > 1 else []) if r and re.match(r"^DB-\d+$", r[0])]
    if not db_rows:
        issues7.append("No datastores (DB-xxx) defined in §9.1.")
    for row in db_rows:
        owner_cell = row[3] if len(row) > 3 else ""
        owners = re.findall(r"\bSVC-\d+\b", owner_cell)
        if len(owners) != 1:
            issues7.append(f"{row[0]}: must have exactly 1 owning SVC-xxx (found {len(owners)}: '{owner_cell}').")
    results.append((7, "No shared datastores; single writer for every piece of data", len(issues7) == 0, issues7))

    # 8. Datastore justified; field-level dictionary; state machines
    issues8: List[str] = []
    sub92 = extract_subsection(sec9, "9.2")
    sub93 = extract_subsection(sec9, "9.3")
    entities = re.findall(r"^###\s+Entity\s*:", sub92, re.MULTILINE)
    state_machines = sorted(set(re.findall(r"^###\s+(SM-\d+)\s*:", sub93, re.MULTILINE)))
    if not entities:
        issues8.append("No '### Entity:' definitions found in §9.2.")
    if not state_machines:
        issues8.append("No '### SM-xxx:' state machines found in §9.3.")
    results.append((8, "Datastore justified; entity dictionary; state machines", len(issues8) == 0, issues8))

    # 9. ID/dedup, consistency, migrations, backup/restore/export/delete defined
    issues9: List[str] = []
    for sub_id, label in [("9.4", "ID/dedup"), ("9.5", "Consistency"), ("9.6", "Migrations"), ("9.7", "Backup/export/delete")]:
        content = extract_subsection(sec9, sub_id).strip()
        if not content or is_placeholder(content):
            issues9.append(f"§{sub_id} ({label}) is empty or placeholder.")
    results.append((9, "ID/dedup, consistency, migrations, backup/export/delete defined", len(issues9) == 0, issues9))

    # 10. Sequence flow for every journey; sync/async & failure rules
    issues10: List[str] = []
    sub101 = extract_subsection(sec10, "10.1")
    sub102 = extract_subsection(sec10, "10.2")
    flws = sorted(set(re.findall(r"^###\s+(FLW-\d+)\s*:", sub102, re.MULTILINE)))
    if len(parse_markdown_table(sub101)) <= 1:
        issues10.append("§10.1 Data flow rules table is empty.")
    if not flws:
        issues10.append("No sequence flows (FLW-xxx) defined in §10.2.")
    if "sequenceDiagram" not in sub102:
        issues10.append("§10.2 has no Mermaid sequenceDiagram.")
    if upstream_ids:
        for jrn in sorted(upstream_ids["journeys"]):
            if not re.search(rf"\b{re.escape(jrn)}\b", sub102):
                issues10.append(f"Upstream {jrn} has no sequence flow in §10.2.")
    results.append((10, "Sequence flow exists for every journey; sync/async & failure rules defined", len(issues10) == 0, issues10))

    # 11. Repo tree, layering, dependency rules, conventions, quality gates, shared policy
    issues11: List[str] = []
    for sub_id in ["7.1", "7.2", "7.3", "7.4", "7.5", "7.6"]:
        c = extract_subsection(sec7, sub_id).strip()
        if not c or is_placeholder(c):
            issues11.append(f"§{sub_id} is empty or placeholder.")
    if "<N>" in extract_subsection(sec7, "7.5"):
        issues11.append("§7.5 Quality gates still contains '<N>' coverage placeholder.")
    results.append((11, "Code architecture, dependency rules, conventions, gates & shared policy defined", len(issues11) == 0, issues11))

    # 12. All versions pinned; dependency policy stated
    issues12: List[str] = []
    stack_table = parse_markdown_table(sec6)
    if len(stack_table) <= 1:
        issues12.append("§6 Technology stack table is empty.")
    else:
        for row in stack_table[1:]:
            if len(row) < 4:
                continue
            layer, choice, ver, lic = row[0], row[1], row[2], row[3]
            if is_na(choice):
                continue
            if is_placeholder(choice):
                issues12.append(f"§6 '{layer}': choice is empty/placeholder.")
                continue
            if is_placeholder(ver) or any(re.search(p, ver.strip(), re.IGNORECASE) for p in UNPINNED_VERSION_PATTERNS):
                issues12.append(f"§6 '{layer}' ({choice}): version '{ver}' is missing or unpinned.")
            if is_placeholder(lic):
                issues12.append(f"§6 '{layer}' ({choice}): licence is empty/placeholder.")
    results.append((12, "All technology versions pinned; dependency policy stated", len(issues12) == 0, issues12))

    # 13. Every external capability has port, adapter, fake, contract tests
    issues13: List[str] = []
    sub121 = extract_subsection(sec12, "12.1")
    port_table = parse_markdown_table(sub121)
    port_rows = [r for r in (port_table[1:] if len(port_table) > 1 else []) if r and re.match(r"^PORT-\d+$", r[0])]
    if not port_rows:
        issues13.append("No ports (PORT-xxx) defined in §12.1.")
    for row in port_rows:
        if len(row) < 7 or is_placeholder(row[4]) or is_placeholder(row[6]):
            issues13.append(f"{row[0]}: missing adapters planned or test double.")
    results.append((13, "Every external capability has port, adapter, fake & contract tests", len(issues13) == 0, issues13))

    # 14. AI abstraction complete (or valid N/A)
    issues14: List[str] = []
    sub122 = extract_subsection(sec12, "12.2").strip()
    if not sub122 or is_placeholder(sub122):
        issues14.append("§12.2 AI/LLM abstraction is empty (fill all rows or state explicit 'N/A — <reason>').")
    results.append((14, "AI abstraction complete (or explicit N/A)", len(issues14) == 0, issues14))

    # 15. Layered test strategy + completion contract for every service
    issues15: List[str] = []
    sub171 = extract_subsection(sec17, "17.1")
    sub173 = extract_subsection(sec17, "17.3")
    if len(parse_markdown_table(sub171)) <= 1:
        issues15.append("§17.1 Test strategy table is empty.")
    cc_svcs = set(re.findall(r"^###\s+Completion contract:\s*(SVC-\d+)", sub173, re.MULTILINE))
    for svc in cat_svcs:
        if svc not in cc_svcs:
            issues15.append(f"{svc}: missing '### Completion contract: {svc}' in §17.3.")
    results.append((15, "Layered test strategy + completion contract for every service", len(issues15) == 0, issues15))

    # 16. AI-output evals defined with thresholds (or explicit N/A)
    issues16: List[str] = []
    if not re.search(r"AI eval|N/A", sub171, re.IGNORECASE):
        issues16.append("§17.1 does not mention AI evals or explicit N/A.")
    results.append((16, "AI-output evals defined with thresholds (verify semantically)", len(issues16) == 0, issues16))

    # 17. Runtime/packaging/updates, environments, CI/CD, rollback, observability
    issues17: List[str] = []
    if len(parse_markdown_table(sec5)) <= 1:
        issues17.append("§5 Runtime/packaging table is empty.")
    if len(parse_markdown_table(sec15)) <= 1:
        issues17.append("§15 Environments table is empty.")
    if not sec16.strip() or is_placeholder(sec16):
        issues17.append("§16 Observability and operations is empty.")
    if not extract_subsection(sec18, "18.2").strip():
        issues17.append("§18.2 Release and rollback strategy is empty.")
    results.append((17, "Runtime/packaging, environments, CI/CD, rollback & observability defined", len(issues17) == 0, issues17))

    # 18. Agent workflow, change control, AGENTS.md & SPEC.md
    issues18: List[str] = []
    if not extract_subsection(sec0, "0.3").strip():
        issues18.append("§0.3 Change control is missing.")
    if len(parse_markdown_table(sec19)) <= 1:
        issues18.append("§19 Developer and agent workflow table is empty.")
    if "AGENTS.md" not in sec19 or "SPEC.md" not in sec19:
        issues18.append("§19 must explicitly list AGENTS.md and per-service SPEC.md.")
    results.append((18, "Agent workflow, change control, AGENTS.md & SPEC.md defined", len(issues18) == 0, issues18))

    # 19. No hidden unknowns + handoff.counts & decision_register match
    issues19: List[str] = []
    for sec_num in range(0, 23):
        if sec_num in {21}:
            continue
        content = strip_code_fences(sections.get(sec_num, ""))
        for pat in HIDDEN_UNKNOWN_PATTERNS:
            for m in re.finditer(pat, content, re.IGNORECASE):
                issues19.append(f"§{sec_num}: hidden unknown/placeholder '{m.group(0)}' found.")

    # Count verification
    apis = sorted(set(re.findall(r"^###\s+(API-\d+)\s*:", sec11, re.MULTILINE)))
    events = sorted(set(re.findall(r"^###\s+(EVT-\d+)\s*:", sec11, re.MULTILINE)))
    integrations = sorted(set(re.findall(r"^###\s+(INT-\d+)\s*:", sec12, re.MULTILINE)))

    q_tables = parse_markdown_table(sec21)
    open_q_count = 0
    for row in q_tables:
        if len(row) >= 5 and re.match(r"^Q-(?:T)?\d+$", row[0]) and row[4].strip().lower() == "open":
            open_q_count += 1

    expected_dec_reg = {
        "total": len(dec_rows),
        "decided": decided_count,
        "undecided": undecided_count,
    }
    for k, actual in expected_dec_reg.items():
        declared = fm_dec_reg.get(k)
        if declared != actual:
            issues19.append(f"decision_register.{k}: frontmatter={declared}, document={actual}.")

    fm_counts = parse_nested_int_block(fm, "counts")
    actual_counts = {
        "adrs": len(adrs),
        "services": len(cat_svcs),
        "datastores": len(db_rows),
        "entities": len(entities),
        "state_machines": len(state_machines),
        "data_flows": len(flws),
        "apis": len(apis),
        "events": len(events),
        "ports": len(port_rows),
        "integrations": len(integrations),
        "open_questions": open_q_count,
    }
    for k, actual in actual_counts.items():
        declared = fm_counts.get(k)
        if declared != actual:
            issues19.append(f"handoff.counts.{k}: frontmatter={declared}, document={actual}.")

    results.append((19, "No hidden unknowns; handoff.counts & decision_register match", len(issues19) == 0, issues19))

    passed = sum(1 for _, _, ok, _ in results if ok)
    return passed, results, hints


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Tech PRD against PRD-Tech-template.md §23.")
    parser.add_argument("tech_prd", help="Path to the Tech PRD markdown file")
    parser.add_argument("--prd", help="Optional path to upstream Non-Tech PRD for traceability checks")
    args = parser.parse_args()

    tech_path = Path(args.tech_prd)
    if not tech_path.is_file():
        print(f"Error: Tech PRD file not found: {tech_path}", file=sys.stderr)
        return 2

    fm, _ = split_frontmatter(tech_path.read_text(encoding="utf-8"))
    upstream_prd = resolve_upstream_prd(tech_path, fm, args.prd)

    passed, results, hints = validate_tech_prd(tech_path, upstream_prd)
    print(f"Tech PRD Mechanical Validation Report: {tech_path}")
    print(f"Upstream Non-Tech PRD: {upstream_prd if upstream_prd else 'None (cross-PRD check skipped)'}")
    print(f"Score: {passed} / 19\n")

    for idx, label, ok, issues in results:
        status = "PASS" if ok else "FAIL"
        print(f"{idx:2d}. [{status}] {label}")
        for issue in issues:
            print(f"      - {issue}")

    if hints:
        print("\nPlanner-Readiness Hints (verify in semantic audit):")
        for h in hints:
            print(f"  - [HINT] {h}")

    return 0 if passed == 19 else 1


if __name__ == "__main__":
    sys.exit(main())
