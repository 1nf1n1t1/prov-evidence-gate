"""Command-line entry point for prov-evidence-gate."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from prov_evidence_gate.router import audit_cases, load_cases_from_json
from prov_evidence_gate.workbench import render_audit_workbench


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit middle-layer LLM pipeline claims with W3C PROV-O, SHACL, and evidence-sufficiency rules."
    )
    parser.add_argument("input_json", type=Path, help="Path to JSON file containing synthetic or pipeline claim cases.")
    parser.add_argument("--out-dir", type=Path, default=Path("out"), help="Output directory for reports and PROV-O traces.")
    parser.add_argument("--shapes", type=Path, default=None, help="Optional custom SHACL shapes Turtle file.")
    args = parser.parse_args(argv)

    cases = load_cases_from_json(args.input_json)
    results = audit_cases(cases, base_dir=args.input_json.parent, shapes_path=args.shapes)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = args.out_dir / "audit_summary.json"
    summary_path.write_text(
        json.dumps([r.to_dict() for r in results], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    ttl_dir = args.out_dir / "prov_traces"
    ttl_dir.mkdir(parents=True, exist_ok=True)
    for res in results:
        (ttl_dir / f"{res.case_id}.ttl").write_text(res.prov_turtle, encoding="utf-8")

    workbench_path = args.out_dir / "audit_workbench.html"
    render_audit_workbench(results, workbench_path)

    counts = Counter(r.decision.value for r in results)
    print(f"Audited {len(results)} claim cases:")
    for res in results:
        flags = ", ".join(res.cascade_flags) if res.cascade_flags else "NONE"
        print(f"  - {res.case_id}: {res.decision.value:<16} | flags=[{flags}]")
    print(f"Summary counts: {dict(counts)}")
    print(f"Artifacts written to: {args.out_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
