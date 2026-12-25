# prov-evidence-gate

A lightweight research prototype for **middle-layer provenance auditing and evidence-sufficiency routing** in knowledge-intensive LLM pipelines (RAG and tool-augmented scientific workflows).

## Why This Exists

In real scientific and technical LLM deployments, reliability often breaks down not inside base model weights alone, but in the middle layer surrounding the model: retrieval chunks that omit experimental conditions, extraction steps that drop units or cite malformed DOIs, or synthesis prompts that silently average conflicting papers behind fluent prose.

`prov-evidence-gate` makes those intermediate pipeline states explicit and auditable by combining four lightweight mechanisms:

1. **W3C PROV-O Trace Generation (`provenance.py`)**: Compiles claim assertions, the responsible agent and model version, upstream pipeline activities, evidence spans, experimental conditions, and cited sources into a standard RDF/Turtle graph (`prov:wasAttributedTo`, `prov:wasAssociatedWith`, `prov:used`, `prov:wasDerivedFrom`, `prov:wasGeneratedBy`, `prov:value`).
2. **W3C SHACL & SPARQL Validation (`shacl_validator.py`, `shapes/middle_layer_audit.shacl.ttl`)**: Runs `pyshacl` to enforce traceable DOI syntax (`^10\.\d{4,9}/.+`), verbatim quote preservation, evidence locators, non-empty measurement units, and domain consistency rules (e.g., rejecting physically impossible pre-heat vs. main-process temperature inversions).
3. **Offline SHA-256 Source Verification (`provenance.py`)**: Verifies local source artifacts against recorded SHA-256 digests before allowing downstream acceptance.
4. **Evidence-Sufficiency & Calibrated Escalation Routing (`sufficiency.py`, `router.py`, `workbench.py`)**: Distinguishes missing experimental conditions, silent cross-condition blending, and genuine conflicts under matched conditions, routing each claim into one of four transparent outcomes (`ACCEPT`, `RETRIEVE_MORE`, `BOUNDED_ABSTAIN`, `ESCALATE_HUMAN`) and rendering a self-contained interactive HTML audit workbench for human reviewers.

```
[Retrieved Spans + Conditions + Local Source Files]
                        |
                        v
        (1) W3C PROV-O Graph Builder (rdflib)
                        |
                        v
     (2) W3C SHACL + SPARQL Validator (pyshacl)
        + Offline SHA-256 Source Byte Check
                        |
                        v
    (3) Condition Coverage & Cross-Source Conflict
        (Matched Conflict vs. Unaligned Blending)
                        |
                        v
      (4) Deterministic Gate & HTML Audit Workbench
    ACCEPT | RETRIEVE_MORE | BOUNDED_ABSTAIN | ESCALATE_HUMAN
```

## Scope & Synthetic Fixtures Notice

This repository is a domain-general research prototype built for reproducible provenance-auditing experiments. All files under `examples/` are **synthetic benchmark fixtures** using placeholder DOIs (`10.9999/mock.*`) and mock source texts; no private, unpublished, or laboratory datasets are included.

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

Run the CLI on the 8 synthetic benchmark cases covering all four routing outcomes:

```bash
PYTHONPATH=src python -m prov_evidence_gate.cli examples/synthetic_cases.json --out-dir out
```

This produces:
- `out/audit_summary.json`: machine-readable audit decisions, cascade flags, SHACL violations, and conflict records.
- `out/prov_traces/<case_id>.ttl`: W3C PROV-O Turtle trace per claim.
- `out/audit_workbench.html`: zero-dependency interactive HTML workbench with decision filters, side-by-side conflicting quotes, and expandable PROV-O traces.

Run the full unit test suite (standard library `unittest`, also compatible with `pytest`):

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Synthetic Cases Included

| Case ID | Middle-Layer Failure Pattern | Expected Decision |
| :--- | :--- | :--- |
| `CASE_01_VERIFIED_CONSENSUS` | Two verified sources (SHA-256 matched), complete conditions, consistent values | `ACCEPT` |
| `CASE_02_MALFORMED_DOI` | Cited source carries fabricated/invalid DOI syntax | `BOUNDED_ABSTAIN` |
| `CASE_03_TEMP_INVERSION` | SPARQL rule catches main sintering temperature < pre-heating temperature | `BOUNDED_ABSTAIN` |
| `CASE_04_TAMPERED_SOURCE` | Local source file bytes fail SHA-256 integrity check | `BOUNDED_ABSTAIN` |
| `CASE_05_MISSING_CONDITION` | Retriever dropped required pH and ionic-strength conditions | `RETRIEVE_MORE` |
| `CASE_06_UNALIGNED_BLENDING` | Two papers disagree numerically because measurement orientations differ | `RETRIEVE_MORE` |
| `CASE_07_MATCHED_CONFLICT` | Two verified papers actively disagree under identical experimental conditions | `ESCALATE_HUMAN` |
| `CASE_08_HIGH_STAKES_SINGLE` | High-stakes safety/clinical claim backed by only a single source | `ESCALATE_HUMAN` |

## Threat Model & Known Limitations

This is a research prototype, not a security product. Please read the following before relying on any decision it emits:

- It audits **structured traces supplied by a pipeline**; it does not call an LLM, a retriever, or a tool. Interaction-level cascading effects (components changing each other's behaviour) are **not** detected yet. Capturing them from real pipeline runs is the main open direction.
- `expected_sha256` values are provided together with the case. A real deployment needs an external trusted registry or signature; here a local file without a pinned digest is reported as `HASH_NOT_PINNED` and never as `VERIFIED`.
- The quote-in-source check (`QUOTE_FOUND` / `QUOTE_NOT_FOUND`) only works on plain-text sources. Other formats (e.g. PDF) are reported as `NOT_CHECKED`.
- DOI validation is syntactic only (no resolver lookup).
- `prov:Agent` attribution and model version are required by the SHACL shapes, but they are self-declared by the pipeline and are not authenticated.
- The temperature-ordering rule in the shapes file is an **illustrative domain-specific constraint** (materials processing); replace or remove it for other domains.

## Repository Structure

```text
prov-evidence-gate/
├── shapes/
│   └── middle_layer_audit.shacl.ttl   # W3C SHACL + SPARQL constraints
├── src/prov_evidence_gate/
│   ├── models.py                      # Typed claim, evidence, and audit dataclasses
│   ├── provenance.py                  # W3C PROV-O RDF builder & SHA-256 verifier
│   ├── shacl_validator.py             # pyshacl validation wrapper
│   ├── sufficiency.py                 # Condition coverage & conflict classification
│   ├── router.py                      # Deterministic 4-way escalation policy
│   ├── workbench.py                   # Interactive HTML audit workbench generator
│   └── cli.py                         # Command-line interface
├── examples/
│   ├── mock_sources/                  # Mock source files for offline SHA-256 checks
│   └── synthetic_cases.json           # 8 synthetic middle-layer audit scenarios
└── tests/
    └── test_gate.py                   # Unit & end-to-end test suite
```

## License

MIT License.
