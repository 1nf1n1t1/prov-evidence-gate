"""Unit tests for W3C PROV-O serialization, SHACL validation, conflict checks, and gate routing."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from prov_evidence_gate.models import ClaimCase, EvidenceItem, GateDecision, SourceArtifact
from prov_evidence_gate.router import audit_case, audit_cases, load_cases_from_json
from prov_evidence_gate.workbench import render_audit_workbench


def _make_source(
    doc_id: str = "SRC_01",
    doi: str = "10.9999/mock.2024.001",
    year: int | None = 2024,
    local_path: str | None = None,
    expected_sha256: str | None = None,
) -> SourceArtifact:
    return SourceArtifact(
        doc_id=doc_id,
        doi=doi,
        publication_year=year,
        title="Synthetic Benchmark Study",
        local_path=local_path,
        expected_sha256=expected_sha256,
    )


def _single_case(case_id, quote="Observed value was 12.4 Barrer at 25 C.", stance="supports",
                 local_path=None, expected_sha256=None, agent="rag_agent_v1") -> ClaimCase:
    return ClaimCase(
        case_id=case_id,
        claim_text="Membrane permeability is 12.4 Barrer at 25 C.",
        pipeline_agent=agent,
        model_version="mock-llm-0.1" if agent else "",
        pipeline_activity="rag_pipeline_v1",
        reported_confidence="high",
        required_conditions=["temperature"],
        evidence=[
            EvidenceItem(
                evidence_id="E1",
                source=_make_source("D1", "10.9999/mock.2024.900", 2024, local_path, expected_sha256),
                locator="p.2",
                verbatim_quote=quote,
                pipeline_step="text_extractor",
                conditions={"temperature": "25 C"},
                measured_value=12.4,
                unit="Barrer",
                stance=stance,
            )
        ],
    )


class ProvEvidenceGateTests(unittest.TestCase):
    def test_accepts_verified_aligned_multi_source_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "doc1.txt"
            p2 = Path(tmp) / "doc2.txt"
            p1.write_text("Measured permeability at 25 C under dry N2 was 12.4 Barrer via constant-volume permeation.", encoding="utf-8")
            p2.write_text("Independent replication yielded 12.9 Barrer at 25 C in dry N2 using constant-volume apparatus.", encoding="utf-8")
            h1 = hashlib.sha256(p1.read_bytes()).hexdigest()
            h2 = hashlib.sha256(p2.read_bytes()).hexdigest()

            case = ClaimCase(
                case_id="C_ACCEPT",
                claim_text="Polymer membrane permeability reaches ~12.4 Barrer at 25 C under dry nitrogen.",
                pipeline_agent="rag_agent_v1",
                model_version="mock-llm-0.1",
                pipeline_activity="rag_pipeline_v1",
                reported_confidence="high",
                required_conditions=["temperature", "atmosphere", "method"],
                evidence=[
                    EvidenceItem(
                        evidence_id="E1",
                        source=_make_source("D1", "10.9999/mock.2024.001", 2024, str(p1), h1),
                        locator="p.4, Table 1",
                        verbatim_quote="Measured permeability at 25 C under dry N2 was 12.4 Barrer via constant-volume permeation.",
                        pipeline_step="table_extractor_v1",
                        conditions={"temperature": "25 C", "atmosphere": "dry N2", "method": "constant-volume"},
                        measured_value=12.4,
                        unit="Barrer",
                    ),
                    EvidenceItem(
                        evidence_id="E2",
                        source=_make_source("D2", "10.9999/mock.2025.002", 2025, str(p2), h2),
                        locator="p.7, Section 3.2",
                        verbatim_quote="Independent replication yielded 12.9 Barrer at 25 C in dry N2 using constant-volume apparatus.",
                        pipeline_step="text_extractor_v1",
                        conditions={"temperature": "25 C", "atmosphere": "dry N2", "method": "constant-volume"},
                        measured_value=12.9,
                        unit="Barrer",
                    ),
                ],
            )
            res = audit_case(case)
            self.assertEqual(res.decision, GateDecision.ACCEPT)
            self.assertTrue(res.shacl_conforms)
            self.assertEqual(res.cascade_flags, [])
            self.assertEqual(res.hash_verification, {"D1": "VERIFIED", "D2": "VERIFIED"})
            self.assertIn("prov:wasDerivedFrom", res.prov_turtle)

    def test_abstains_on_invalid_doi_via_shacl(self) -> None:
        case = ClaimCase(
            case_id="C_BAD_DOI",
            claim_text="Catalyst turnover frequency exceeds 400 h^-1 under ambient conditions.",
            pipeline_agent="rag_agent_v1",
                model_version="mock-llm-0.1",
                pipeline_activity="rag_pipeline_v1",
            reported_confidence="high",
            required_conditions=["temperature"],
            evidence=[
                EvidenceItem(
                    evidence_id="E1",
                    source=_make_source("D1", doi="NOT_A_VALID_DOI", year=2024),
                    locator="p.2",
                    verbatim_quote="Observed turnover frequency was 412 h^-1 at 25 C.",
                    pipeline_step="llm_extractor",
                    conditions={"temperature": "25 C"},
                    measured_value=412.0,
                    unit="h^-1",
                )
            ],
        )
        res = audit_case(case)
        self.assertEqual(res.decision, GateDecision.BOUNDED_ABSTAIN)
        self.assertFalse(res.shacl_conforms)
        self.assertIn("SHACL_VIOLATION", res.cascade_flags)

    def test_abstains_on_sparql_temperature_inversion(self) -> None:
        case = ClaimCase(
            case_id="C_TEMP_INVERSION",
            claim_text="Ceramic powder was pre-heated at 900 C and sintered at 650 C.",
            pipeline_agent="rag_agent_v1",
                model_version="mock-llm-0.1",
                pipeline_activity="protocol_planner_v1",
            reported_confidence="medium",
            required_conditions=["atmosphere"],
            evidence=[
                EvidenceItem(
                    evidence_id="E1",
                    source=_make_source("D1", "10.9999/mock.2024.010", 2024),
                    locator="p.3, Methods",
                    verbatim_quote="Powder underwent pre-heating at 900 C followed by sintering at 650 C in air.",
                    pipeline_step="protocol_extractor",
                    conditions={"atmosphere": "air"},
                    preheat_temp_c=900.0,
                    main_temp_c=650.0,
                )
            ],
        )
        res = audit_case(case)
        self.assertEqual(res.decision, GateDecision.BOUNDED_ABSTAIN)
        self.assertFalse(res.shacl_conforms)
        self.assertTrue(any("temperature" in v.message.lower() for v in res.shacl_violations))

    def test_abstains_on_missing_unit_via_sparql(self) -> None:
        case = ClaimCase(
            case_id="C_NO_UNIT",
            claim_text="Measured tensile modulus equals 340.",
            pipeline_agent="rag_agent_v1",
                model_version="mock-llm-0.1",
                pipeline_activity="rag_pipeline_v1",
            reported_confidence="high",
            required_conditions=["temperature"],
            evidence=[
                EvidenceItem(
                    evidence_id="E1",
                    source=_make_source("D1", "10.9999/mock.2024.011", 2024),
                    locator="p.5",
                    verbatim_quote="Sample A exhibited a tensile modulus value of 340 at 25 C.",
                    pipeline_step="llm_extractor",
                    conditions={"temperature": "25 C"},
                    measured_value=340.0,
                    unit="",
                )
            ],
        )
        res = audit_case(case)
        self.assertEqual(res.decision, GateDecision.BOUNDED_ABSTAIN)
        self.assertFalse(res.shacl_conforms)

    def test_abstains_on_sha256_hash_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "tampered.txt"
            p.write_bytes(b"Modified file contents")
            case = ClaimCase(
                case_id="C_HASH_MISMATCH",
                claim_text="Membrane flux stabilizes at 42 L m^-2 h^-1 after 12 hours.",
                pipeline_agent="rag_agent_v1",
                model_version="mock-llm-0.1",
                pipeline_activity="rag_pipeline_v1",
                reported_confidence="high",
                required_conditions=["temperature"],
                evidence=[
                    EvidenceItem(
                        evidence_id="E1",
                        source=_make_source(
                            "D1",
                            "10.9999/mock.2024.020",
                            2024,
                            local_path=str(p),
                            expected_sha256="0" * 64,
                        ),
                        locator="p.6",
                        verbatim_quote="Steady-state flux reached 42 L m^-2 h^-1 at 25 C after 12 hours.",
                        pipeline_step="text_extractor",
                        conditions={"temperature": "25 C"},
                        measured_value=42.0,
                        unit="L m^-2 h^-1",
                    )
                ],
            )
            res = audit_case(case)
            self.assertEqual(res.decision, GateDecision.BOUNDED_ABSTAIN)
            self.assertIn("HASH_MISMATCH", res.cascade_flags)

    def test_retrieves_more_when_required_condition_dropped(self) -> None:
        case = ClaimCase(
            case_id="C_DROPPED_COND",
            claim_text="Hydrogel swelling ratio reaches 18.5 after 24 h immersion.",
            pipeline_agent="rag_agent_v1",
                model_version="mock-llm-0.1",
                pipeline_activity="rag_pipeline_v1",
            reported_confidence="high",
            required_conditions=["temperature", "ph", "ionic_strength"],
            evidence=[
                EvidenceItem(
                    evidence_id="E1",
                    source=_make_source("D1", "10.9999/mock.2024.030", 2024),
                    locator="p.3, Fig. 2",
                    verbatim_quote="Equilibrium swelling ratio reached 18.5 at 37 C after 24 h.",
                    pipeline_step="chunk_retriever",
                    conditions={"temperature": "37 C"},
                    measured_value=18.5,
                    unit="g/g",
                )
            ],
        )
        res = audit_case(case)
        self.assertEqual(res.decision, GateDecision.RETRIEVE_MORE)
        self.assertTrue(res.shacl_conforms)
        self.assertIn("OMITTED_CONDITION", res.cascade_flags)
        self.assertEqual(res.missing_conditions_by_evidence["E1"], ["ph", "ionic_strength"])

    def test_retrieves_more_on_unaligned_condition_blending(self) -> None:
        case = ClaimCase(
            case_id="C_UNALIGNED_BLEND",
            claim_text="Reported thermal conductivity of composite film is approximately 4.2 W/mK.",
            pipeline_agent="rag_agent_v1",
                model_version="mock-llm-0.1",
                pipeline_activity="rag_pipeline_v1",
            reported_confidence="high",
            required_conditions=["temperature", "direction"],
            evidence=[
                EvidenceItem(
                    evidence_id="E1",
                    source=_make_source("D1", "10.9999/mock.2024.041", 2024),
                    locator="p.2",
                    verbatim_quote="In-plane thermal conductivity measured 7.4 W/mK at 25 C.",
                    pipeline_step="rag_retriever",
                    conditions={"temperature": "25 C", "direction": "in-plane"},
                    measured_value=7.4,
                    unit="W/mK",
                ),
                EvidenceItem(
                    evidence_id="E2",
                    source=_make_source("D2", "10.9999/mock.2024.042", 2024),
                    locator="p.8",
                    verbatim_quote="Through-plane thermal conductivity was 1.1 W/mK at 25 C.",
                    pipeline_step="rag_retriever",
                    conditions={"temperature": "25 C", "direction": "through-plane"},
                    measured_value=1.1,
                    unit="W/mK",
                ),
            ],
        )
        res = audit_case(case)
        self.assertEqual(res.decision, GateDecision.RETRIEVE_MORE)
        self.assertIn("UNALIGNED_CONDITION_DISCREPANCY", res.cascade_flags)

    def test_escalates_human_on_matched_condition_conflict(self) -> None:
        case = ClaimCase(
            case_id="C_TRUE_CONFLICT",
            claim_text="Enzyme X retains >85% activity after 60 min at 55 C and pH 7.0.",
            pipeline_agent="rag_agent_v1",
                model_version="mock-llm-0.1",
                pipeline_activity="rag_pipeline_v1",
            reported_confidence="high",
            required_conditions=["temperature", "ph", "duration"],
            evidence=[
                EvidenceItem(
                    evidence_id="E1",
                    source=_make_source("D1", "10.9999/mock.2023.051", 2023),
                    locator="p.4, Fig. 3A",
                    verbatim_quote="At 55 C and pH 7.0 for 60 min, Enzyme X retained 88% residual activity.",
                    pipeline_step="rag_retriever",
                    conditions={"temperature": "55 C", "ph": "7.0", "duration": "60 min"},
                    measured_value=88.0,
                    unit="%",
                    stance="supports",
                ),
                EvidenceItem(
                    evidence_id="E2",
                    source=_make_source("D2", "10.9999/mock.2025.052", 2025),
                    locator="p.6, Table 2",
                    verbatim_quote="Under 55 C, pH 7.0, 60 min incubation, Enzyme X activity dropped to 41%.",
                    pipeline_step="rag_retriever",
                    conditions={"temperature": "55 C", "ph": "7.0", "duration": "60 min"},
                    measured_value=41.0,
                    unit="%",
                    stance="contradicts",
                ),
            ],
        )
        res = audit_case(case)
        self.assertEqual(res.decision, GateDecision.ESCALATE_HUMAN)
        self.assertIn("MATCHED_CONDITION_CONFLICT", res.cascade_flags)
        self.assertEqual(len(res.conflict_details), 1)

    def test_end_to_end_synthetic_examples_and_workbench(self) -> None:
        examples_json = Path(__file__).resolve().parents[1] / "examples" / "synthetic_cases.json"
        if not examples_json.exists():
            self.skipTest("Synthetic examples file not generated yet")
        cases = load_cases_from_json(examples_json)
        results = audit_cases(cases, base_dir=examples_json.parent)
        self.assertGreaterEqual(len(results), 7)
        decisions = {r.decision for r in results}
        self.assertEqual(
            decisions,
            {
                GateDecision.ACCEPT,
                GateDecision.RETRIEVE_MORE,
                GateDecision.BOUNDED_ABSTAIN,
                GateDecision.ESCALATE_HUMAN,
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            html_out = Path(tmp) / "workbench.html"
            render_audit_workbench(results, html_out)
            content = html_out.read_text(encoding="utf-8")
            self.assertIn("Middle-Layer LLM Provenance Audit Workbench", content)
            self.assertIn("prov:wasDerivedFrom", content)

    # ---- regression tests added after external review ----
    def test_local_file_without_pinned_digest_is_never_verified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "doc.txt"
            p.write_text("Observed value was 12.4 Barrer at 25 C.", encoding="utf-8")
            res = audit_case(_single_case("C_UNPINNED", local_path=str(p), expected_sha256=None))
            self.assertEqual(res.hash_verification["D1"], "HASH_NOT_PINNED")
            self.assertEqual(res.decision, GateDecision.BOUNDED_ABSTAIN)
            self.assertIn("HASH_NOT_PINNED", res.cascade_flags)

    def test_fabricated_quote_not_in_source_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "doc.txt"
            p.write_text("The paper only reports a permeability of 3.1 Barrer.", encoding="utf-8")
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            res = audit_case(_single_case("C_FAKE_QUOTE", local_path=str(p), expected_sha256=digest))
            self.assertEqual(res.quote_verification["E1"], "QUOTE_NOT_FOUND")
            self.assertEqual(res.decision, GateDecision.BOUNDED_ABSTAIN)
            self.assertIn("QUOTE_NOT_IN_SOURCE", res.cascade_flags)

    def test_single_contradicting_source_is_not_accepted(self) -> None:
        res = audit_case(_single_case("C_ONLY_CONTRADICTS", stance="contradicts"))
        self.assertEqual(res.decision, GateDecision.BOUNDED_ABSTAIN)
        self.assertIn("NO_SUPPORTING_EVIDENCE", res.cascade_flags)

    def test_claim_without_attributable_agent_fails_shacl(self) -> None:
        res = audit_case(_single_case("C_NO_AGENT", agent=""))
        self.assertEqual(res.decision, GateDecision.BOUNDED_ABSTAIN)
        self.assertFalse(res.shacl_conforms)
        self.assertTrue(any("agent" in v.message.lower() for v in res.shacl_violations))

    def test_verified_single_source_with_agent_trace_is_accepted(self) -> None:
        quote = "Observed value was 12.4 Barrer at 25 C."
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "doc.txt"
            p.write_text(quote, encoding="utf-8")
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            res = audit_case(_single_case("C_OK", local_path=str(p), expected_sha256=digest))
            self.assertEqual(res.decision, GateDecision.ACCEPT)
            self.assertEqual(res.quote_verification["E1"], "QUOTE_FOUND")
            self.assertIn("wasAttributedTo", res.prov_turtle)
            self.assertIn("modelVersion", res.prov_turtle)
            self.assertIn("used", res.prov_turtle)


if __name__ == "__main__":
    unittest.main()
