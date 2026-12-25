"""Condition-alignment and cross-source conflict analysis for evidence sufficiency."""
from __future__ import annotations

from itertools import combinations
from typing import Any

from prov_evidence_gate.models import ClaimCase, EvidenceItem


def check_condition_coverage(case: ClaimCase) -> dict[str, list[str]]:
    """Return missing required experimental condition dimensions per evidence record."""
    missing: dict[str, list[str]] = {}
    for ev in case.evidence:
        absent = [
            dim
            for dim in case.required_conditions
            if not str(ev.conditions.get(dim, "")).strip()
        ]
        if absent:
            missing[ev.evidence_id] = absent
    return missing


def _conditions_match(a: EvidenceItem, b: EvidenceItem, dims: list[str]) -> bool:
    """Two evidence items have matched conditions if all required dims are present and equal."""
    for dim in dims:
        va = str(a.conditions.get(dim, "")).strip().lower()
        vb = str(b.conditions.get(dim, "")).strip().lower()
        if not va or not vb or va != vb:
            return False
    return True


def _condition_differences(a: EvidenceItem, b: EvidenceItem, dims: list[str]) -> dict[str, tuple[str, str]]:
    diffs: dict[str, tuple[str, str]] = {}
    for dim in dims:
        va = str(a.conditions.get(dim, "")).strip()
        vb = str(b.conditions.get(dim, "")).strip()
        if va.lower() != vb.lower():
            diffs[dim] = (va or "<missing>", vb or "<missing>")
    return diffs


def detect_cross_source_conflicts(case: ClaimCase) -> list[dict[str, Any]]:
    """Inspect pairs of evidence records from distinct sources for stance or numeric conflicts.

    Distinguishes two middle-layer failure mechanisms:
      1. MATCHED_CONDITION_CONFLICT: two independent sources agree on experimental conditions
         yet disagree in stance or quantitative value beyond relative_conflict_tol.
      2. UNALIGNED_CONDITION_DISCREPANCY: two sources disagree in numeric value or stance,
         but their reported experimental conditions differ or are incomplete (classic silent
         condition-blending failure in naive RAG pipelines).
    """
    conflicts: list[dict[str, Any]] = []
    for a, b in combinations(case.evidence, 2):
        if a.source.doc_id == b.source.doc_id:
            continue

        stance_clash = (
            {a.stance.lower(), b.stance.lower()} == {"supports", "contradicts"}
        )
        numeric_clash = False
        rel_diff: float | None = None

        if (
            a.measured_value is not None
            and b.measured_value is not None
            and a.unit
            and b.unit
            and a.unit.strip().lower() == b.unit.strip().lower()
        ):
            denom = max(abs(a.measured_value), abs(b.measured_value), 1e-12)
            rel_diff = abs(a.measured_value - b.measured_value) / denom
            if rel_diff > case.relative_conflict_tol:
                numeric_clash = True

        if not (stance_clash or numeric_clash):
            continue

        matched = _conditions_match(a, b, case.required_conditions)
        conflict_type = (
            "MATCHED_CONDITION_CONFLICT" if matched else "UNALIGNED_CONDITION_DISCREPANCY"
        )
        conflicts.append(
            {
                "type": conflict_type,
                "evidence_a": a.evidence_id,
                "doc_a": a.source.doc_id,
                "doi_a": a.source.doi,
                "quote_a": a.verbatim_quote,
                "value_a": a.measured_value,
                "unit_a": a.unit,
                "stance_a": a.stance,
                "evidence_b": b.evidence_id,
                "doc_b": b.source.doc_id,
                "doi_b": b.source.doi,
                "quote_b": b.verbatim_quote,
                "value_b": b.measured_value,
                "unit_b": b.unit,
                "stance_b": b.stance,
                "relative_diff": round(rel_diff, 4) if rel_diff is not None else None,
                "condition_differences": _condition_differences(a, b, case.required_conditions),
            }
        )
    return conflicts
