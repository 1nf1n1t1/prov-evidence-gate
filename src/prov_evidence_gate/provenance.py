"""W3C PROV-O RDF serialization and offline SHA-256 source-byte provenance verification."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from rdflib import Graph, Literal, Namespace, RDF, URIRef
from rdflib.namespace import DCTERMS, PROV, XSD

from prov_evidence_gate.models import ClaimCase, SourceArtifact

PEG = Namespace("https://w3id.org/prov-evidence-gate/")
FABIO = Namespace("http://purl.org/spar/fabio/")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def compute_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a local file in streaming 1 MiB chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_source_hashes(case: ClaimCase, base_dir: Path | None = None) -> dict[str, str]:
    """Verify local source files against expected SHA-256 digests when declared.

    Returns a mapping doc_id -> status in:
      VERIFIED | HASH_MISMATCH | MISSING_LOCAL_FILE | INVALID_DIGEST_FORMAT | UNDECLARED
    """
    statuses: dict[str, str] = {}
    seen: dict[str, SourceArtifact] = {}
    for ev in case.evidence:
        seen[ev.source.doc_id] = ev.source

    for doc_id, src in seen.items():
        if not src.local_path and not src.expected_sha256:
            statuses[doc_id] = "UNDECLARED"
            continue
        if src.expected_sha256 and not SHA256_RE.match(src.expected_sha256):
            statuses[doc_id] = "INVALID_DIGEST_FORMAT"
            continue
        if not src.local_path:
            statuses[doc_id] = "MISSING_LOCAL_FILE"
            continue
        candidate = Path(src.local_path)
        if not candidate.is_absolute() and base_dir is not None:
            candidate = base_dir / candidate
        if not candidate.is_file():
            statuses[doc_id] = "MISSING_LOCAL_FILE"
            continue
        actual = compute_sha256(candidate)
        if src.expected_sha256 and actual != src.expected_sha256:
            statuses[doc_id] = "HASH_MISMATCH"
        else:
            statuses[doc_id] = "VERIFIED"
    return statuses


def _safe_slug(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", raw.strip()) or "unknown"


def build_prov_graph(case: ClaimCase) -> Graph:
    """Compile a ClaimCase and its middle-layer evidence spans into a W3C PROV-O RDF graph."""
    g = Graph()
    g.bind("peg", PEG)
    g.bind("prov", PROV)
    g.bind("fabio", FABIO)
    g.bind("dcterms", DCTERMS)
    g.bind("xsd", XSD)

    claim_uri = URIRef(f"{PEG}claim/{_safe_slug(case.case_id)}")
    g.add((claim_uri, RDF.type, PEG.ClaimAssertion))
    g.add((claim_uri, RDF.type, PROV.Entity))
    if case.claim_text:
        g.add((claim_uri, PEG.claimText, Literal(case.claim_text)))
    if case.reported_confidence:
        g.add((claim_uri, PEG.reportedConfidence, Literal(case.reported_confidence)))

    if case.pipeline_activity:
        act_uri = URIRef(f"{PEG}activity/{_safe_slug(case.pipeline_activity)}")
        g.add((act_uri, RDF.type, PROV.Activity))
        g.add((claim_uri, PROV.wasGeneratedBy, act_uri))

    for ev in case.evidence:
        ev_uri = URIRef(f"{PEG}evidence/{_safe_slug(case.case_id)}_{_safe_slug(ev.evidence_id)}")
        doc_uri = URIRef(f"{PEG}source/{_safe_slug(ev.source.doc_id)}")
        step_uri = URIRef(f"{PEG}activity/{_safe_slug(ev.pipeline_step)}")

        g.add((ev_uri, RDF.type, PEG.EvidenceRecord))
        g.add((ev_uri, RDF.type, PROV.Entity))
        g.add((claim_uri, PEG.hasEvidenceRecord, ev_uri))

        g.add((step_uri, RDF.type, PROV.Activity))
        g.add((ev_uri, PROV.wasGeneratedBy, step_uri))

        g.add((doc_uri, RDF.type, FABIO.ResearchPaper))
        g.add((doc_uri, RDF.type, PROV.Entity))
        g.add((ev_uri, PROV.wasDerivedFrom, doc_uri))

        if ev.source.doi:
            g.add((doc_uri, DCTERMS.identifier, Literal(ev.source.doi, datatype=XSD.string)))
        if ev.source.publication_year is not None:
            g.add((doc_uri, DCTERMS.date, Literal(str(ev.source.publication_year), datatype=XSD.gYear)))
        if ev.source.title:
            g.add((doc_uri, DCTERMS.title, Literal(ev.source.title, datatype=XSD.string)))
        if ev.source.expected_sha256:
            g.add((doc_uri, PEG.sourceSha256, Literal(ev.source.expected_sha256, datatype=XSD.string)))

        if ev.verbatim_quote:
            g.add((ev_uri, PROV.value, Literal(ev.verbatim_quote, datatype=XSD.string)))
        if ev.locator:
            g.add((ev_uri, PEG.evidenceLocator, Literal(ev.locator, datatype=XSD.string)))
        if ev.measured_value is not None:
            g.add((ev_uri, PEG.measuredValue, Literal(ev.measured_value, datatype=XSD.decimal)))
        if ev.unit is not None:
            g.add((ev_uri, PEG.unit, Literal(ev.unit, datatype=XSD.string)))
        if ev.preheat_temp_c is not None:
            g.add((ev_uri, PEG.preheatTempC, Literal(ev.preheat_temp_c, datatype=XSD.decimal)))
        if ev.main_temp_c is not None:
            g.add((ev_uri, PEG.mainTempC, Literal(ev.main_temp_c, datatype=XSD.decimal)))

        for cond_key, cond_val in sorted(ev.conditions.items()):
            if cond_val is not None and str(cond_val).strip():
                g.add((ev_uri, PEG[f"cond_{_safe_slug(cond_key)}"], Literal(str(cond_val).strip(), datatype=XSD.string)))

    return g
