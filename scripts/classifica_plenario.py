#!/usr/bin/env python3
"""Aplica classificação territorial conservadora ao diagnóstico do plenário."""
import json
from collections import Counter
from pathlib import Path

from scripts.classificador_territorial import classify_session_decisions

source = Path("data/reports/plenario_probe.json")
target = Path("data/reports/plenario_territorial.json")
report = json.loads(source.read_text(encoding="utf-8"))
api = report.get("api_probe") or {}
decisions = api.get("session_decisions") or []
classified = classify_session_decisions(decisions)

proposal_rows = []
seen = set()
for decision in classified:
    for proposal in decision.get("proposals", []):
        key = (proposal.get("proposal_id"), decision.get("session_id"), decision.get("description"))
        if key in seen:
            continue
        seen.add(key)
        proposal_rows.append({
            "session_id": decision.get("session_id"),
            "session_title": decision.get("session_title"),
            "session_date": decision.get("session_date"),
            "decision": decision.get("description"),
            "outcome": decision.get("outcome"),
            "proposal_id": proposal.get("proposal_id"),
            "reference": proposal.get("reference"),
            "official_metadata": proposal.get("official_metadata"),
            "territorial_impact": proposal.get("territorial_impact"),
        })

counts = Counter(
    row["territorial_impact"]["classification"] for row in proposal_rows
)
output = {
    "checked_at": report.get("checked_at"),
    "scope": "diagnostic_only_no_telegram",
    "sessions_checked": len(api.get("session_details") or []),
    "decisions_extracted": len(decisions),
    "proposal_decision_references": len(proposal_rows),
    "territorial_classification_counts": dict(counts),
    "direct_capital_candidates": [
        row for row in proposal_rows
        if row["territorial_impact"]["classification"] == "direct"
    ],
    "needs_review": [
        row for row in proposal_rows
        if row["territorial_impact"]["classification"] == "needs_review"
    ],
    "all_classified_references": proposal_rows,
}
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({
    "decisions": len(decisions),
    "proposal_decision_references": len(proposal_rows),
    "classification_counts": dict(counts),
    "direct_capital_candidates": len(output["direct_capital_candidates"]),
    "needs_review": len(output["needs_review"]),
    "report": str(target),
}, ensure_ascii=False))
