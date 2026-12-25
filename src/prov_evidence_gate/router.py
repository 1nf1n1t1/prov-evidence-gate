"""Deterministic middle-layer routing policy combining PROV-O, SHACL, hash checks, and sufficiency."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from prov_evidence_gate.models import (
    AuditResult,
    ClaimCase,
    EvidenceItem,
    GateDecision,
    SourceArtifact,
)
from prov_evidence_gate.provenance import build_prov_graph, verify_quotes_in_sources, verify_source_hashes
from prov_evidence_gate.shacl_validator import validate_prov_graph
from prov_evidence_gate.sufficiency import check_condition_coverage, detect_cross_source_conflicts


def audit_case(
    case: ClaimCase,
    base_dir: Path | None = None,
    shapes_path: Path | None = None,
) -> AuditResult:
    """Audit a single claim case and emit a W3C PROV-O trace plus calibrated gate decision."""
    prov_graph = build_prov_graph(case)
    prov_turtle = prov_graph.serialize(format="turtle")

    shacl_conforms, shacl_violations = validate_prov_graph(prov_graph, shapes_path=shapes_path)
    hash_status = verify_source_hashes(case, base_dir=base_dir)
    quote_status = verify_quotes_in_sources(case, base_dir=base_dir)
    missing_conds = check_condition_coverage(case)
    conflicts = detect_cross_source_conflicts(case)

    cascade_flags: list[str] = []
    if not case.evidence:
        cascade_flags.append("NO_EVIDENCE")

    bad_hashes = {
        doc_id: st
        for doc_id, st in hash_status.items()
        if st in {"HASH_MISMATCH", "HASH_NOT_PINNED", "MISSING_LOCAL_FILE", "INVALID_DIGEST_FORMAT"}
    }
    for st in sorted(set(bad_hashes.values())):
        cascade_flags.append(st)

    bad_quotes = [eid for eid, st in quote_status.items() if st == "QUOTE_NOT_FOUND"]
    if bad_quotes:
        cascade_flags.append("QUOTE_NOT_IN_SOURCE")

    supporting = [ev for ev in case.evidence if ev.stance.lower() == "supports"]
    if case.evidence and not supporting:
        cascade_flags.append("NO_SUPPORTING_EVIDENCE")

    if not shacl_conforms:
        cascade_flags.append("SHACL_VIOLATION")

    matched_conflicts = [c for c in conflicts if c["type"] == "MATCHED_CONDITION_CONFLICT"]
    unaligned_conflicts = [c for c in conflicts if c["type"] == "UNALIGNED_CONDITION_DISCREPANCY"]

    if matched_conflicts:
        cascade_flags.append("MATCHED_CONDITION_CONFLICT")
    if unaligned_conflicts:
        cascade_flags.append("UNALIGNED_CONDITION_DISCREPANCY")
    if missing_conds:
        cascade_flags.append("OMITTED_CONDITION")

    unique_docs = {ev.source.doc_id for ev in case.evidence}
    if len(unique_docs) == 1 and case.reported_confidence == "low":
        cascade_flags.append("SINGLE_LOW_CONF_SOURCE")
    if case.high_stakes and len(unique_docs) < 2:
        cascade_flags.append("HIGH_STAKES_SINGLE_SOURCE")

    # Priority 1: Broken provenance, missing/tampered bytes, or SHACL constraint violations
    if not case.evidence or bad_hashes or bad_quotes or not supporting or not shacl_conforms:
        reasons = []
        if not case.evidence:
            reasons.append("no provenance-tracked evidence records were supplied")
        elif not supporting:
            reasons.append("no evidence record actually supports the claim")
        if bad_hashes:
            reasons.append(f"local source integrity could not be established ({bad_hashes})")
        if bad_quotes:
            reasons.append(f"quoted text not found in the cited source for evidence {bad_quotes}")
        if not shacl_conforms:
            reasons.append(f"{len(shacl_violations)} W3C SHACL constraint violation(s) detected")
        decision = GateDecision.BOUNDED_ABSTAIN
        rationale = "Abstaining from confident synthesis because " + "; ".join(reasons) + "."
        recommended_action = (
            "Block fluent answer generation; repair missing DOI/quote/unit provenance or re-verify source files."
        )

    # Priority 2: Verified sources actively conflict under aligned conditions
    elif matched_conflicts:
        decision = GateDecision.ESCALATE_HUMAN
        rationale = (
            f"Detected {len(matched_conflicts)} cross-source conflict(s) under matched experimental conditions; "
            "averaging or selecting one source silently would miscalibrate user trust."
        )
        recommended_action = (
            "Surface conflicting verbatim quotes side by side and escalate to a domain reviewer for adjudication."
        )

    # Priority 3: Condition omission, silent cross-condition blending, or low-confidence single source
    elif unaligned_conflicts or missing_conds or (len(unique_docs) == 1 and case.reported_confidence == "low"):
        reasons = []
        if unaligned_conflicts:
            reasons.append(
                f"{len(unaligned_conflicts)} cross-source discrepancy case(s) with unaligned experimental conditions"
            )
        if missing_conds:
            reasons.append(
                f"omitted required condition dimensions in {len(missing_conds)} evidence record(s)"
            )
        if len(unique_docs) == 1 and case.reported_confidence == "low":
            reasons.append("only a single low-confidence source is available")
        decision = GateDecision.RETRIEVE_MORE
        rationale = "Evidence is structurally traceable but insufficient: " + "; ".join(reasons) + "."
        recommended_action = (
            "Trigger targeted middle-layer retrieval for missing experimental conditions or corroborating sources "
            "before issuing a final claim."
        )

    # Priority 4: High-stakes claim relying on a single source
    elif case.high_stakes and len(unique_docs) < 2:
        decision = GateDecision.ESCALATE_HUMAN
        rationale = (
            "Claim is marked high-stakes but backed by only one source document; "
            "independent corroboration or human sign-off is required."
        )
        recommended_action = "Escalate to domain reviewer or require a second independent source."

    # Priority 5: Provenance verified, SHACL conforms, conditions aligned, no conflict
    else:
        decision = GateDecision.ACCEPT
        rationale = (
            f"All W3C PROV-O/SHACL constraints satisfied across {len(unique_docs)} source(s) "
            "with complete required conditions and no cross-source conflict."
        )
        recommended_action = "Proceed to answer synthesis with attached PROV-O citation trace."

    return AuditResult(
        case_id=case.case_id,
        claim_text=case.claim_text,
        decision=decision,
        rationale=rationale,
        cascade_flags=cascade_flags,
        shacl_conforms=shacl_conforms,
        shacl_violations=shacl_violations,
        missing_conditions_by_evidence=missing_conds,
        hash_verification=hash_status,
        quote_verification=quote_status,
        conflict_details=conflicts,
        recommended_action=recommended_action,
        prov_turtle=prov_turtle,
    )


def load_cases_from_json(path: Path) -> list[ClaimCase]:
    """Load ClaimCase definitions from a structured JSON file."""
    raw: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    cases: list[ClaimCase] = []
    for item in raw:
        evidence_list: list[EvidenceItem] = []
        for ev in item.get("evidence", []):
            src_raw = ev["source"]
            source = SourceArtifact(
                doc_id=src_raw["doc_id"],
                doi=src_raw.get("doi", ""),
                publication_year=src_raw.get("publication_year"),
                title=src_raw.get("title", ""),
                local_path=src_raw.get("local_path"),
                expected_sha256=src_raw.get("expected_sha256"),
            )
            evidence_list.append(
                EvidenceItem(
                    evidence_id=ev["evidence_id"],
                    source=source,
                    locator=ev.get("locator", ""),
                    verbatim_quote=ev.get("verbatim_quote", ""),
                    pipeline_step=ev.get("pipeline_step", "unknown_step"),
                    conditions=ev.get("conditions", {}),
                    measured_value=ev.get("measured_value"),
                    unit=ev.get("unit"),
                    preheat_temp_c=ev.get("preheat_temp_c"),
                    main_temp_c=ev.get("main_temp_c"),
                    stance=ev.get("stance", "supports"),
                )
            )
        cases.append(
            ClaimCase(
                case_id=item["case_id"],
                claim_text=item.get("claim_text", ""),
                pipeline_activity=item.get("pipeline_activity", "rag_synthesis_step"),
                reported_confidence=item.get("reported_confidence", "medium"),
                required_conditions=item.get("required_conditions", []),
                evidence=evidence_list,
                relative_conflict_tol=float(item.get("relative_conflict_tol", 0.15)),
                high_stakes=bool(item.get("high_stakes", False)),
                pipeline_agent=item.get("pipeline_agent", ""),
                model_version=item.get("model_version", ""),
                executed_at=item.get("executed_at", ""),
            )
        )
    return cases


def audit_cases(
    cases: list[ClaimCase],
    base_dir: Path | None = None,
    shapes_path: Path | None = None,
) -> list[AuditResult]:
    """Audit a batch of ClaimCase instances."""
    return [audit_case(case, base_dir=base_dir, shapes_path=shapes_path) for case in cases]
