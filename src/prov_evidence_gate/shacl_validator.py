"""W3C SHACL validation wrapper using pyshacl."""
from __future__ import annotations

from pathlib import Path

from pyshacl import validate
from rdflib import Graph, Namespace, RDF

from prov_evidence_gate.models import ShaclViolation

SH = Namespace("http://www.w3.org/ns/shacl#")
DEFAULT_SHAPES_PATH = Path(__file__).resolve().parents[2] / "shapes" / "middle_layer_audit.shacl.ttl"


def validate_prov_graph(
    data_graph: Graph,
    shapes_path: Path | None = None,
) -> tuple[bool, list[ShaclViolation]]:
    """Validate an RDF/PROV-O graph against W3C SHACL shapes (including SPARQL rules)."""
    shape_file = shapes_path or DEFAULT_SHAPES_PATH
    shapes_graph = Graph()
    shapes_graph.parse(shape_file, format="turtle")

    conforms, results_graph, _ = validate(
        data_graph=data_graph,
        shacl_graph=shapes_graph,
        inference="none",
        abort_on_first=False,
        allow_infos=False,
        allow_warnings=False,
        advanced=True,
    )

    violations: list[ShaclViolation] = []
    if not conforms:
        for result in results_graph.subjects(RDF.type, SH.ValidationResult):
            focus = str(results_graph.value(result, SH.focusNode) or "")
            path = str(results_graph.value(result, SH.resultPath) or "")
            shape = str(results_graph.value(result, SH.sourceShape) or "")
            msg = str(results_graph.value(result, SH.resultMessage) or "SHACL constraint violated.")
            violations.append(
                ShaclViolation(
                    focus_node=focus,
                    result_path=path,
                    source_shape=shape,
                    message=msg,
                )
            )
    violations.sort(key=lambda v: (v.focus_node, v.message))
    return bool(conforms), violations
