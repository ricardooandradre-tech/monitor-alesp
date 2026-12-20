"""Classificação territorial conservadora de decisões plenárias da ALESP."""
from __future__ import annotations

import re
import unicodedata


def _plain(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", value).strip().lower()


def classify_territorial_impact(decision: dict) -> dict:
    """Classifica apenas evidências explícitas; não presume impacto local."""
    parts = []
    for key in ("description",):
        if decision.get(key):
            parts.append((key, str(decision[key])))
    for proposal in decision.get("proposals", []):
        metadata = proposal.get("official_metadata") or {}
        for key in ("summary", "description"):
            if metadata.get(key):
                parts.append((f"proposal.{key}", str(metadata[key])))
        if metadata.get("indexers"):
            parts.append(("proposal.indexers", "; ".join(map(str, metadata["indexers"]))))
    text = _plain(" ".join(value for _, value in parts))

    direct_patterns = (
        r"\bmunicipio de sao paulo\b",
        r"\bcidade de sao paulo\b",
        r"\bcapital paulista\b",
        r"\bna capital\b",
        r"\bno municipio de sao paulo\b",
        r"\bprefeitura (?:do|de) municipio de sao paulo\b",
        r"\brede municipal de sao paulo\b",
        r"\bservico municipal de sao paulo\b",
    )
    for pattern in direct_patterns:
        match = re.search(pattern, text)
        if match:
            matched = match.group(0)
            evidence = next(
                ((field, original) for field, original in parts
                 if _plain(original).find(matched) >= 0),
                (parts[0][0], parts[0][1]) if parts else ("", ""),
            )
            return {
                "classification": "direct",
                "confidence": "high",
                "basis": evidence[0],
                "evidence": evidence[1],
                "reason": "Referência inequívoca ao Município ou à capital de São Paulo.",
            }

    # "Estado de São Paulo" e "Assembleia Legislativa do Estado de São Paulo"
    # não são evidência de impacto específico na capital.
    state_only = bool(re.search(r"\bestado de sao paulo\b", text))
    bare_city = bool(re.search(r"\bsao paulo\b", text))
    if state_only and not re.search(r"\bmunicipio de sao paulo\b|\bcidade de sao paulo\b|\bcapital paulista\b", text):
        return {
            "classification": "indirect",
            "confidence": "medium",
            "basis": "proposal.summary_or_indexers",
            "evidence": "Referência ao Estado de São Paulo, sem localização específica na capital.",
            "reason": "Abrangência estadual não comprova impacto direto na cidade.",
        }
    if bare_city:
        return {
            "classification": "needs_review",
            "confidence": "low",
            "basis": "combined_text",
            "evidence": "Menção a São Paulo sem qualificação suficiente para distinguir município e Estado.",
            "reason": "A referência geográfica é ambígua.",
        }
    if text:
        return {
            "classification": "indirect",
            "confidence": "low",
            "basis": "proposal.summary_or_decision",
            "evidence": "Matéria de abrangência geral/estadual, sem referência territorial específica à capital.",
            "reason": "Não foi encontrada evidência explícita de incidência territorial na capital.",
        }
    return {
        "classification": "no_evidence",
        "confidence": "low",
        "basis": None,
        "evidence": None,
        "reason": "Não há texto suficiente para avaliar o vínculo territorial.",
    }


def classify_session_decisions(decisions: list[dict]) -> list[dict]:
    """Retorna cópias das decisões com classificação individual por matéria."""
    output = []
    for decision in decisions:
        row = dict(decision)
        proposals = []
        for proposal in decision.get("proposals", []):
            item = dict(proposal)
            item["territorial_impact"] = classify_territorial_impact({
                "description": decision.get("description"),
                "proposals": [proposal],
            })
            proposals.append(item)
        row["proposals"] = proposals
        row["territorial_impact"] = classify_territorial_impact(decision)
        output.append(row)
    return output
