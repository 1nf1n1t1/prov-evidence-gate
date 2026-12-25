"""Generate a zero-dependency interactive HTML audit workbench for human trust calibration."""
from __future__ import annotations

import html
from collections import Counter
from pathlib import Path

from prov_evidence_gate.models import AuditResult

BADGE_COLORS = {
    "ACCEPT": ("#0F5132", "#D1E7DD"),
    "RETRIEVE_MORE": ("#664D03", "#FFF3CD"),
    "BOUNDED_ABSTAIN": ("#842029", "#F8D7DA"),
    "ESCALATE_HUMAN": ("#084298", "#CFE2FF"),
}


def render_audit_workbench(results: list[AuditResult], out_path: Path) -> None:
    """Write a self-contained HTML workbench displaying provenance traces, flags, and conflicts."""
    counts = Counter(r.decision.value for r in results)

    cards_html: list[str] = []
    for res in results:
        fg, bg = BADGE_COLORS.get(res.decision.value, ("#1F2937", "#E5E7EB"))
        flags_html = "".join(
            f'<span class="flag">{html.escape(f)}</span>' for f in res.cascade_flags
        ) or '<span class="flag ok">NO_CASCADE_FLAGS</span>'

        shacl_block = ""
        if res.shacl_violations:
            items = "".join(
                f"<li><strong>{html.escape(v.message)}</strong> "
                f"<code>{html.escape(v.focus_node)}</code></li>"
                for v in res.shacl_violations
            )
            shacl_block = f'<div class="box warn"><h4>W3C SHACL Violations ({len(res.shacl_violations)})</h4><ul>{items}</ul></div>'

        missing_block = ""
        if res.missing_conditions_by_evidence:
            items = "".join(
                f"<li><code>{html.escape(eid)}</code>: missing {html.escape(', '.join(dims))}</li>"
                for eid, dims in res.missing_conditions_by_evidence.items()
            )
            missing_block = f'<div class="box amber"><h4>Omitted Experimental Conditions</h4><ul>{items}</ul></div>'

        conflict_block = ""
        if res.conflict_details:
            blocks = []
            for c in res.conflict_details:
                diff_str = f" (rel diff: {c['relative_diff']*100:.1f}%)" if c["relative_diff"] is not None else ""
                cond_diff = ", ".join(
                    f"{k}: {v[0]} vs {v[1]}" for k, v in c.get("condition_differences", {}).items()
                )
                blocks.append(
                    f'<div class="conflict-pair">'
                    f'<div class="conflict-head">{html.escape(c["type"])}{html.escape(diff_str)}</div>'
                    f'<div class="quote-grid">'
                    f'<div><strong>{html.escape(c["doc_a"])}</strong> ({html.escape(c["doi_a"])})<br>'
                    f'<em>"{html.escape(c["quote_a"])}"</em></div>'
                    f'<div><strong>{html.escape(c["doc_b"])}</strong> ({html.escape(c["doi_b"])})<br>'
                    f'<em>"{html.escape(c["quote_b"])}"</em></div>'
                    f'</div>'
                    + (f'<div class="cond-diff">Condition differences: {html.escape(cond_diff)}</div>' if cond_diff else "")
                    + "</div>"
                )
            conflict_block = f'<div class="box blue"><h4>Cross-Source Conflict Evidence</h4>{"".join(blocks)}</div>'

        hash_items = ", ".join(
            f"{doc}: {st}" for doc, st in sorted(res.hash_verification.items())
        ) or "none"
        quote_items = ", ".join(
            f"{eid}: {st}" for eid, st in sorted(res.quote_verification.items())
        ) or "none"

        cards_html.append(
            f'<article class="card" data-decision="{html.escape(res.decision.value)}">'
            f'<div class="card-top">'
            f'<div><span class="case-id">{html.escape(res.case_id)}</span></div>'
            f'<span class="badge" style="color:{fg};background:{bg};">{html.escape(res.decision.value)}</span>'
            f'</div>'
            f'<h3>{html.escape(res.claim_text)}</h3>'
            f'<p class="rationale"><strong>Gate rationale:</strong> {html.escape(res.rationale)}</p>'
            f'<p class="action"><strong>Recommended action:</strong> {html.escape(res.recommended_action)}</p>'
            f'<div class="meta-row"><strong>Source SHA-256 verification:</strong> <code>{html.escape(hash_items)}</code><br><strong>Quote-in-source check:</strong> <code>{html.escape(quote_items)}</code></div>'
            f'<div class="flags">{flags_html}</div>'
            f'{shacl_block}{missing_block}{conflict_block}'
            f'<details><summary>Inspect W3C PROV-O Turtle Trace</summary>'
            f'<pre>{html.escape(res.prov_turtle)}</pre></details>'
            f'</article>'
        )

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>prov-evidence-gate | Middle-Layer Audit Workbench</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 0; background: #F8FAFC; color: #1E293B; line-height: 1.5; }}
  header {{ background: #1B365D; color: #FFFFFF; padding: 22px 28px; }}
  header h1 {{ margin: 0 0 4px 0; font-size: 20px; }}
  header p {{ margin: 0; font-size: 13px; opacity: 0.88; }}
  main {{ max-width: 1020px; margin: 22px auto; padding: 0 18px 40px 18px; }}
  .summary {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 18px; }}
  .kpi {{ background: #FFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 12px 14px; cursor: pointer; }}
  .kpi.active {{ border-color: #1B365D; box-shadow: 0 0 0 2px rgba(27,54,93,0.15); }}
  .kpi .num {{ font-size: 24px; font-weight: 700; color: #1B365D; }}
  .kpi .lbl {{ font-size: 12px; color: #475569; text-transform: uppercase; letter-spacing: 0.4px; }}
  .toolbar {{ margin-bottom: 16px; display: flex; gap: 8px; flex-wrap: wrap; }}
  button {{ border: 1px solid #CBD5E1; background: #FFF; padding: 6px 12px; border-radius: 6px; cursor: pointer; font-size: 13px; }}
  button.active {{ background: #1B365D; color: #FFF; border-color: #1B365D; }}
  .card {{ background: #FFF; border: 1px solid #E2E8F0; border-radius: 10px; padding: 16px 18px; margin-bottom: 14px; }}
  .card-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }}
  .case-id {{ font-family: ui-monospace, SFMono-Regular, monospace; font-size: 12px; color: #64748B; font-weight: 600; }}
  .badge {{ font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 999px; letter-spacing: 0.4px; }}
  h3 {{ margin: 4px 0 8px 0; font-size: 15.5px; color: #0F172A; }}
  p.rationale, p.action {{ margin: 4px 0; font-size: 13.5px; }}
  .meta-row {{ font-size: 12.5px; color: #475569; margin: 8px 0; }}
  .flags {{ display: flex; gap: 6px; flex-wrap: wrap; margin: 8px 0; }}
  .flag {{ font-size: 11px; font-family: ui-monospace, monospace; background: #F1F5F9; color: #334155; padding: 2px 7px; border-radius: 4px; border: 1px solid #E2E8F0; }}
  .flag.ok {{ background: #ECFDF5; color: #065F46; border-color: #A7F3D0; }}
  .box {{ border-radius: 6px; padding: 10px 12px; margin: 10px 0; font-size: 13px; }}
  .box h4 {{ margin: 0 0 6px 0; font-size: 12.5px; text-transform: uppercase; }}
  .box ul {{ margin: 0; padding-left: 18px; }}
  .box.warn {{ background: #FEF2F2; border: 1px solid #FECACA; }}
  .box.amber {{ background: #FFFBEB; border: 1px solid #FDE68A; }}
  .box.blue {{ background: #EFF6FF; border: 1px solid #BFDBFE; }}
  .quote-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 6px; }}
  .quote-grid div {{ background: #FFF; padding: 8px 10px; border-radius: 5px; border: 1px solid #DBEAFE; font-size: 12.5px; }}
  .conflict-head {{ font-weight: 700; font-size: 12px; color: #1D4ED8; }}
  .cond-diff {{ margin-top: 6px; font-size: 12px; color: #334155; }}
  details {{ margin-top: 10px; }}
  summary {{ cursor: pointer; font-size: 12.5px; font-weight: 600; color: #1B365D; }}
  pre {{ background: #0F172A; color: #E2E8F0; padding: 12px; border-radius: 6px; overflow-x: auto; font-size: 11.5px; margin-top: 8px; }}
</style>
</head>
<body>
<header>
  <h1>prov-evidence-gate: Middle-Layer LLM Provenance Audit Workbench</h1>
  <p>W3C PROV-O + SHACL structural validation, condition-alignment checks, and calibrated human escalation.</p>
</header>
<main>
  <section class="summary">
    <div class="kpi" onclick="document.getElementById('btn-ACCEPT').click()"><div class="num">{counts.get("ACCEPT", 0)}</div><div class="lbl">Accept</div></div>
    <div class="kpi" onclick="document.getElementById('btn-RETRIEVE_MORE').click()"><div class="num">{counts.get("RETRIEVE_MORE", 0)}</div><div class="lbl">Retrieve More</div></div>
    <div class="kpi" onclick="document.getElementById('btn-BOUNDED_ABSTAIN').click()"><div class="num">{counts.get("BOUNDED_ABSTAIN", 0)}</div><div class="lbl">Bounded Abstain</div></div>
    <div class="kpi" onclick="document.getElementById('btn-ESCALATE_HUMAN').click()"><div class="num">{counts.get("ESCALATE_HUMAN", 0)}</div><div class="lbl">Escalate Human</div></div>
  </section>
  <div class="toolbar">
    <button class="active" onclick="filterCards('ALL', this)">All ({len(results)})</button>
    <button id="btn-ACCEPT" onclick="filterCards('ACCEPT', this)">Accept</button>
    <button id="btn-RETRIEVE_MORE" onclick="filterCards('RETRIEVE_MORE', this)">Retrieve More</button>
    <button id="btn-BOUNDED_ABSTAIN" onclick="filterCards('BOUNDED_ABSTAIN', this)">Bounded Abstain</button>
    <button id="btn-ESCALATE_HUMAN" onclick="filterCards('ESCALATE_HUMAN', this)">Escalate Human</button>
  </div>
  {"".join(cards_html)}
</main>
<script>
function filterCards(decision, btn) {{
  document.querySelectorAll('.toolbar button').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('.card').forEach(c => {{
    c.style.display = (decision === 'ALL' || c.dataset.decision === decision) ? 'block' : 'none';
  }});
}}
</script>
</body>
</html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page, encoding="utf-8")
