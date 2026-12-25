"""Typed data models for middle-layer provenance auditing and escalation routing."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class GateDecision(str, Enum):
    """Calibrated middle-layer routing outcomes."""

    ACCEPT = "ACCEPT"
    RETRIEVE_MORE = "RETRIEVE_MORE"
    BOUNDED_ABSTAIN = "BOUNDED_ABSTAIN"
    ESCALATE_HUMAN = "ESCALATE_HUMAN"


@dataclass(frozen=True)
class SourceArtifact:
    """Metadata and optional local byte digest for a cited primary source."""

    doc_id: str
    doi: str
    publication_year: int | None
    title: str = ""
    local_path: str | None = None
    expected_sha256: str | None = None


@dataclass(frozen=True)
class EvidenceItem:
    """Single extracted evidence span produced by an upstream retrieval or extraction step."""

    evidence_id: str
    source: SourceArtifact
    locator: str
    verbatim_quote: str
    pipeline_step: str
    conditions: dict[str, str] = field(default_factory=dict)
    measured_value: float | None = None
    unit: str | None = None
    preheat_temp_c: float | None = None
    main_temp_c: float | None = None
    stance: str = "supports"  # supports | contradicts | neutral


@dataclass(frozen=True)
class ClaimCase:
    """A candidate scientific claim together with its middle-layer pipeline evidence."""

    case_id: str
    claim_text: str
    pipeline_activity: str
    reported_confidence: str  # high | medium | low
    required_conditions: list[str]
    evidence: list[EvidenceItem]
    relative_conflict_tol: float = 0.15
    high_stakes: bool = False
    pipeline_agent: str = ""
    model_version: str = ""
    executed_at: str = ""


@dataclass(frozen=True)
class ShaclViolation:
    """Structured record of one W3C SHACL validation violation."""

    focus_node: str
    result_path: str
    source_shape: str
    message: str


@dataclass(frozen=True)
class AuditResult:
    """Full middle-layer audit record for one claim case."""

    case_id: str
    claim_text: str
    decision: GateDecision
    rationale: str
    cascade_flags: list[str]
    shacl_conforms: bool
    shacl_violations: list[ShaclViolation]
    missing_conditions_by_evidence: dict[str, list[str]]
    hash_verification: dict[str, str]
    quote_verification: dict[str, str]
    conflict_details: list[dict[str, Any]]
    recommended_action: str
    prov_turtle: str

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["decision"] = self.decision.value
        return payload
