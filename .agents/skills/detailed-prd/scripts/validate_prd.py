#!/usr/bin/env python3
"""
Automated validator for Non-Technical PRDs following documents/PRD-Non-Tech/PRD-Template.md.

Checks all mechanically verifiable items of §15 Validation Checklist using only the
Python 3 standard library.

Usage:
    python3 .agents/skills/detailed-prd/scripts/validate_prd.py <path-to-prd.md>
"""

import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

FORBIDDEN_TECH_TERMS = [
    r"\bdatabase\b",
    r"\bdatabases\b",
    r"\bapi\b",
    r"\bapis\b",
    r"\bserver\b",
    r"\bservers\b",
    r"\bmicroservice\b",
    r"\bmicroservices\b",
    r"\bmonolith\b",
    r"\bframework\b",
    r"\bframeworks\b",
    r"\bcloud\b",
    r"\bcluster\b",
    r"\bcontainer\b",
    r"\bload balancer\b",
    r"\bqueue\b",
    r"\bbroker\b",
    r"\bkubernetes\b",
    r"\bdocker\b",
    r"\baws\b",
    r"\bgcp\b",
    r"\bazure\b",
    r"\bsql\b",
    r"\bnosql\b",
    r"\bpostgres\b",
    r"\bpostgresql\b",
    r"\bmysql\b",
    r"\bmongodb\b",
    r"\bredis\b",
    r"\bcache\b",
    r"\bcaching\b",
    r"\bschema\b",
    r"\borm\b",
    r"\bmigration\b",
    r"\bbackend\b",
    r"\bfrontend\b",
    r"\bendpoint\b",
    r"\bendpoints\b",
    r"\brest\b",
    r"\brestful\b",
    r"\bgraphql\b",
    r"\bgrpc\b",
    r"\bwebhook\b",
    r"\bwebhooks\b",
    r"\bjson\b",
    r"\bxml\b",
    r"\byaml\b",
    r"\bhttp\b",
    r"\bhttps\b",
    r"\bcron\b",
    r"\bpayload\b",
    r"\bjwt\b",
    r"\boauth\b",
    r"\boauth2\b",
    r"\bsdk\b",
    r"\bcli\b",
    r"\blatency\b",
    r"\bcdn\b",
    r"\bserverless\b",
    r"\bkafka\b",
    r"\brabbitmq\b",
    r"\breact\b",
    r"\bvue\b",
    r"\bangular\b",
    r"\bnext\.js\b",
    r"\btypescript\b",
    r"\bjavascript\b",
    r"\bpython\b",
    r"\bnode\.js\b",
    r"\bswift\b",
    r"\bkotlin\b",
    r"\bflutter\b",
    r"\bdom\b",
    r"\bcss\b",
    r"\bhtml\b",
    r"\brepo\b",
    r"\brepository\b",
    r"\bgit\b",
    r"\bci/cd\b",
    # Subtle / veiled file, format, or implementation terms
    r"\burl\b",
    r"\burls\b",
    r"\bpdf\b",
    r"\bpdfs\b",
    r"\bcsv\b",
    r"\bspreadsheet\b",
    r"\bweb address\b",
    r"\bsource document\b",
    r"\bparsed\b",
    r"\bparsing\b",
    r"\bsync\b",
    r"\bsyncing\b",
    r"\bregex\b",
]

HIDDEN_UNKNOWN_PATTERNS = [
    r"\bTBD\b",
    r"\bTODO\b",
    r"\?\?\?",
    r"\bto be decided\b",
    r"\bto be determined\b",
    r"<…>",
    r"<\.\.\.>",
]


def split_frontmatter(text: str) -> Tuple[str, str]:
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.DOTALL)
    if not match:
        return "", text
    return match.group(1), match.group(2)


def parse_counts_from_frontmatter(fm: str) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    in_counts = False
    for line in fm.splitlines():
        if re.match(r"^\s*counts\s*:", line):
            in_counts = True
            continue
        if in_counts:
            m = re.match(r"^\s{4,}([a-z_]+)\s*:\s*(\d+)", line)
            if m:
                counts[m.group(1)] = int(m.group(2))
            elif line.strip() and not line.startswith("    ") and not line.strip().startswith("#"):
                in_counts = False
    return counts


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
    if not v or v in {"-", "—", "N/A", "n/a", "…", "..."}:
        return True
    if re.fullmatch(r"<[^>]+>", v):
        return True
    return False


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


def validate_prd(path: Path) -> Tuple[int, List[Tuple[int, str, bool, List[str]]], List[str]]:
    text = path.read_text(encoding="utf-8")
    fm, body = split_frontmatter(text)
    sections = extract_sections(body)
    results: List[Tuple[int, str, bool, List[str]]] = []

    sec1 = sections.get(1, "")
    sec2 = sections.get(2, "")
    sec4 = sections.get(4, "")
    sec5 = sections.get(5, "")
    sec6 = sections.get(6, "")
    sec8 = sections.get(8, "")
    sec12 = sections.get(12, "")
    sec14 = sections.get(14, "")

    # 1. Original idea preserved verbatim in §1.1
    sub11 = extract_subsection(sec1, "1.1").strip()
    issues1: List[str] = []
    if not sub11 or "<paste the user's raw idea exactly as given>" in sub11:
        issues1.append("§1.1 is empty or still contains the template placeholder.")
    results.append((1, "Original idea preserved verbatim in §1.1", len(issues1) == 0, issues1))

    # Extract Personas, Goals, Metrics, Journeys, FRs
    personas = sorted(set(re.findall(r"^###\s+(PER-\d+)", sec2, re.MULTILINE)))
    goals = set(re.findall(r"\b(G-\d+)\b", sec1))
    metrics = set(re.findall(r"\b(MET-\d+)\b", sec1))

    jrn_matches = list(re.finditer(r"^##\s+(JRN-\d+)\s*:.*$", sec4, re.MULTILINE))
    journeys: Dict[str, str] = {}
    for i, m in enumerate(jrn_matches):
        start = m.end()
        end = jrn_matches[i + 1].start() if i + 1 < len(jrn_matches) else len(sec4)
        journeys[m.group(1)] = sec4[start:end]

    fr_matches = list(re.finditer(r"^##\s+(FR-\d+)\s*:.*$", sec5, re.MULTILINE))
    frs: Dict[str, str] = {}
    for i, m in enumerate(fr_matches):
        start = m.end()
        end = fr_matches[i + 1].start() if i + 1 < len(fr_matches) else len(sec5)
        frs[m.group(1)] = sec5[start:end]

    # 2. Every persona appears in at least one journey
    issues2: List[str] = []
    if not personas:
        issues2.append("No personas (PER-xxx) defined in §2.1.")
    for per in personas:
        if not re.search(rf"\b{re.escape(per)}\b", sec4):
            issues2.append(f"{per} is never referenced in any journey in §4.")
    results.append((2, "Every persona appears in at least one journey", len(issues2) == 0, issues2))

    # 3. Every journey has a failure path, and every step references the requirements it needs
    issues3: List[str] = []
    if not journeys:
        issues3.append("No journeys (JRN-xxx) defined in §4.")
    for jrn_id, jrn_body in journeys.items():
        table = parse_markdown_table(jrn_body)
        data_rows = table[1:] if len(table) > 1 else []
        if not data_rows:
            issues3.append(f"{jrn_id} has no step rows.")
            continue
        has_failure_path = False
        for row in data_rows:
            if len(row) < 5:
                continue
            step_num, alt_path = row[0], row[4]
            row_joined = " | ".join(row)
            if not is_placeholder(alt_path):
                has_failure_path = True
            if not re.search(r"\bFR-\d+\b", row_joined):
                issues3.append(f"{jrn_id} step {step_num} does not reference any FR-xxx.")
        if not has_failure_path:
            issues3.append(f"{jrn_id} has no substantive alternate/failure path.")
    results.append(
        (3, "Every journey has a failure path, and every step references the requirements it needs", len(issues3) == 0, issues3)
    )

    # 4. Every FR has priority, persona, journey link, >=1 Given/When/Then AC, and error behaviour
    issues4: List[str] = []
    if not frs:
        issues4.append("No functional requirements (FR-xxx) defined in §5.")
    for fr_id, fr_body in frs.items():
        prio_m = re.search(r"\*\*Priority:\*\*\s*`?(must|should|could|wont)`?", fr_body, re.IGNORECASE)
        if not prio_m:
            issues4.append(f"{fr_id}: missing or invalid Priority (must/should/could/wont).")
        per_line = re.search(r"\*\*Persona\(s\):\*\*(.*)", fr_body)
        if not per_line or not re.search(r"\bPER-\d+\b", per_line.group(1)):
            issues4.append(f"{fr_id}: missing Persona(s) PER-xxx link.")
        jrn_line = re.search(r"\*\*Journey\(s\):\*\*(.*)", fr_body)
        if not jrn_line or not re.search(r"\bJRN-\d+\b", jrn_line.group(1)):
            issues4.append(f"{fr_id}: missing Journey(s) JRN-xxx link.")
        ac_matches = re.findall(
            r"Given\s+.+?,?\s+when\s+.+?,?\s+then\s+.+", fr_body, re.IGNORECASE
        )
        if not ac_matches:
            issues4.append(f"{fr_id}: missing ≥1 Acceptance Criterion in Given/When/Then format.")
        err_line = re.search(r"\*\*Empty / loading / error behaviour:\*\*(.*)", fr_body)
        if not err_line or is_placeholder(err_line.group(1)):
            issues4.append(f"{fr_id}: missing Empty / loading / error behaviour.")
    results.append(
        (
            4,
            "Every FR has priority, persona, journey link, ≥1 Given/When/Then AC, and error behaviour",
            len(issues4) == 0,
            issues4,
        )
    )

    # 5. Every FR is linked to a goal or metric (no orphan features)
    issues5: List[str] = []
    for fr_id, fr_body in frs.items():
        why_m = re.search(r"\*\*Why it matters:\*\*(.*)", fr_body)
        if not why_m:
            issues5.append(f"{fr_id}: missing 'Why it matters' line.")
            continue
        linked_g = re.findall(r"\bG-\d+\b", why_m.group(1))
        linked_m = re.findall(r"\bMET-\d+\b", why_m.group(1))
        valid_link = any(g in goals for g in linked_g) or any(m in metrics for m in linked_m)
        if not valid_link:
            issues5.append(f"{fr_id}: not linked to a defined Goal (G-xx) or Metric (MET-xxx).")
        if not re.search(rf"\b{re.escape(fr_id)}\b", sec14):
            issues5.append(f"{fr_id}: missing from §14 Traceability summary.")
    results.append((5, "Every FR is linked to a goal or metric (no orphan features)", len(issues5) == 0, issues5))

    # 6. Every business rule has a worked example
    issues6: List[str] = []
    br_table = parse_markdown_table(sec6)
    br_rows = [r for r in br_table[1:] if r and re.match(r"^BR-\d+$", r[0])] if len(br_table) > 1 else []
    for row in br_rows:
        if len(row) < 4 or is_placeholder(row[3]):
            issues6.append(f"{row[0]}: missing concrete worked example.")
    results.append((6, "Every business rule has a worked example", len(issues6) == 0, issues6))

    # 7. Quality expectations have measurable numbers, or an open question explaining why not
    issues7: List[str] = []
    nfr_table = parse_markdown_table(sec8)
    nfr_rows = [r for r in nfr_table[1:] if r and re.match(r"^NFR-\d+$", r[0])] if len(nfr_table) > 1 else []
    if not nfr_rows:
        issues7.append("No quality expectations (NFR-xxx) defined in §8.")
    for row in nfr_rows:
        nfr_id = row[0]
        target = row[3] if len(row) > 3 else ""
        if is_placeholder(target):
            issues7.append(f"{nfr_id}: measurable target is empty or placeholder.")
        elif not re.search(r"\d|\bQ-\d+\b|\bWCAG\b", target):
            issues7.append(
                f"{nfr_id}: target '{target}' has no measurable number and does not cite an open Q-xxx."
            )
    results.append(
        (
            7,
            "Quality expectations have measurable numbers, or an open question explaining why not",
            len(issues7) == 0,
            issues7,
        )
    )

    # 8. Roles/permission matrix covers every FR
    issues8: List[str] = []
    sub22 = extract_subsection(sec2, "2.2")
    for fr_id in frs:
        if not re.search(rf"\b{re.escape(fr_id)}\b", sub22):
            issues8.append(f"{fr_id}: not explicitly covered in §2.2 Roles and permissions matrix.")
    results.append((8, "Roles/permission matrix covers every FR", len(issues8) == 0, issues8))

    # 9. No technology terms appear anywhere (scan §1.2 through §14)
    issues9: List[str] = []
    scan_parts = []
    # For section 1, exclude §1.1 verbatim idea
    sec1_without_11 = re.sub(
        r"^##\s+1\.1\b.*?(?=^##\s+1\.2\b|\Z)", "", sec1, flags=re.MULTILINE | re.DOTALL
    )
    scan_parts.append((1, sec1_without_11))
    for num in range(2, 15):
        if num in sections:
            scan_parts.append((num, sections[num]))
    for sec_num, content in scan_parts:
        for pat in FORBIDDEN_TECH_TERMS:
            for m in re.finditer(pat, content, re.IGNORECASE):
                issues9.append(f"§{sec_num}: forbidden technical term '{m.group(0)}' found.")
    results.append((9, "No technology terms appear anywhere", len(issues9) == 0, issues9))

    # 10. All unknowns are Q- or ASM- items, none are hidden in prose
    issues10: List[str] = []
    for sec_num, content in scan_parts:
        if sec_num in {11, 12}:
            continue
        for pat in HIDDEN_UNKNOWN_PATTERNS:
            for m in re.finditer(pat, content, re.IGNORECASE):
                issues10.append(f"§{sec_num}: hidden unknown/placeholder '{m.group(0)}' found in prose.")
    results.append(
        (10, "All unknowns are Q- or ASM- items, none are hidden in prose", len(issues10) == 0, issues10)
    )

    # 11. handoff.counts matches the document (open_questions counts Status == 'open' only)
    issues11: List[str] = []
    fm_counts = parse_counts_from_frontmatter(fm)
    q_table = parse_markdown_table(sec12)
    q_rows_all = [r for r in (q_table[1:] if len(q_table) > 1 else []) if len(r) >= 6 and re.match(r"^Q-\d+$", r[0])]
    open_q_rows = [r for r in q_rows_all if r[5].strip().lower() == "open"]
    answered_q_rows = [r for r in q_rows_all if r[5].strip().lower() == "answered"]
    actual_counts = {
        "personas": len(personas),
        "journeys": len(journeys),
        "functional_requirements": len(frs),
        "business_rules": len(br_rows),
        "quality_expectations": len(nfr_rows),
        "open_questions": len(open_q_rows),
    }
    for key, actual in actual_counts.items():
        declared = fm_counts.get(key)
        if declared != actual:
            note = (
                f" (note: counts Status=='open' only; {len(answered_q_rows)} answered Q-item(s) excluded)"
                if key == "open_questions" and answered_q_rows
                else ""
            )
            issues11.append(f"handoff.counts.{key}: frontmatter={declared}, document={actual}.{note}")
    results.append((11, "handoff.counts matches the document", len(issues11) == 0, issues11))

    # Architect-Readiness Mechanical Hints (advisory warnings for semantic auditor)
    hints: List[str] = []
    nfr_by_id = {r[0]: r for r in nfr_rows if len(r) >= 4}
    if "NFR-008" in nfr_by_id:
        nfr8_text = " ".join(nfr_by_id["NFR-008"])
        if re.search(r"\bdesktop\b", nfr8_text, re.IGNORECASE) and not re.search(
            r"\b(windows|macos|mac\b|linux|browser|installed)\b", nfr8_text, re.IGNORECASE
        ):
            hints.append(
                "NFR-008 mentions 'desktop' without specifying installed app vs. browser-opened workspace or supported OSes (Windows/macOS/Linux)."
            )
    if "NFR-002" in nfr_by_id and "NFR-008" in nfr_by_id:
        nfr2_text = " ".join(nfr_by_id["NFR-002"])
        nfr8_text = " ".join(nfr_by_id["NFR-008"])
        if re.search(r"\bdesktop\b", nfr8_text, re.IGNORECASE) and re.search(r"\b99(\.\d+)?%", nfr2_text):
            hints.append(
                "NFR-002 uses a 99% uptime target for a desktop product; verify whether startup time + zero data loss is more appropriate."
            )
    for fr_id, fr_body in frs.items():
        prio_m = re.search(r"\*\*Priority:\*\*\s*`?(must|should|could|wont)`?", fr_body, re.IGNORECASE)
        if prio_m and prio_m.group(1).lower() in {"should", "could"}:
            if re.search(r"\b(NFR-003|NFR-007|delete|deletion|clear all personal data)\b", fr_body, re.IGNORECASE):
                hints.append(
                    f"{fr_id} has priority '{prio_m.group(1)}' but references privacy/compliance/deletion (NFR-003/NFR-007); check if it should be split or raised to 'must'."
                )
    if answered_q_rows:
        hints.append(
            f"§12 contains {len(answered_q_rows)} answered Q-item(s) and {len(open_q_rows)} open Q-item(s); handoff.counts.open_questions={len(open_q_rows)} reflects open items only."
        )

    passed = sum(1 for _, _, ok, _ in results if ok)
    return passed, results, hints


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python3 validate_prd.py <path-to-prd.md>", file=sys.stderr)
        return 2

    prd_path = Path(sys.argv[1])
    if not prd_path.is_file():
        print(f"Error: file not found: {prd_path}", file=sys.stderr)
        return 2

    passed, results, hints = validate_prd(prd_path)
    print(f"PRD Mechanical Validation Report: {prd_path}")
    print(f"Score: {passed} / 11\n")
    for idx, label, ok, issues in results:
        status = "PASS" if ok else "FAIL"
        print(f"{idx:2d}. [{status}] {label}")
        for issue in issues:
            print(f"      - {issue}")

    if hints:
        print("\nArchitect-Readiness Hints (verify in semantic audit):")
        for h in hints:
            print(f"  - [HINT] {h}")

    return 0 if passed == 11 else 1


if __name__ == "__main__":
    sys.exit(main())
