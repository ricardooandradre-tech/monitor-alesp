"""Classificação territorial conservadora de decisões plenárias da ALESP."""
from __future__ import annotations

import re
import unicodedata


def _plain(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", value).strip().lower()


DIRECT_PATTERNS = (
    r"\bmunicipio de sao paulo\b",
    r"\bcidade de sao paulo\b",
    r"\bcapital paulista\b",
    r"\bprefeitura (?:do|de) municipio de sao paulo\b",
    r"\brede municipal de sao paulo\b",
    r"\bservico municipal de sao paulo\b",
)
STATE_SCOPE_PATTERNS = (
    r"\bem todo o estado de sao paulo\b",
    r"\bem todo estado de sao paulo\b",
    r"\bno estado de sao paulo\b",
    r"\bno territorio do estado de sao paulo\b",
    r"\bpor todo o estado de sao paulo\b",
    r"\bna rede estadual paulista\b",
)


def _parts(decision: dict) -> list[tuple[str, str]]:
    parts = []
    if decision.get("description"):
        parts.append(("decision.description", str(decision["description"])))
    for proposal in decision.get("proposals", []):
        metadata = proposal.get("official_metadata") or {}
        for key in ("summary", "description"):
            if metadata.get(key):
                parts.append((f"proposal.{key}", str(metadata[key])))
        if metadata.get("indexers"):
            for value in metadata["indexers"]:
                if value:
                    parts.append(("proposal.indexers", str(value)))
    return parts


def _evidence(parts: list[tuple[str, str]], patterns: tuple[str, ...]):
    for field, original in parts:
        normalized = _plain(original)
        for pattern in patterns:
            match = re.search(pattern, normalized)
            if match:
                return field, match.group(0)
    return None


def classify_territorial_impact(decision: dict) -> dict:
    """Classifica evidência textual sem inferir abrangência pela ausência de local."""
    parts = _parts(decision)

    direct = _evidence(parts, DIRECT_PATTERNS)
    if direct:
        return {
            "classification": "direct",
            "confidence": "high",
            "basis": direct[0],
            "evidence": direct[1],
            "reason": "Referência inequívoca ao Município ou à cidade de São Paulo.",
        }

    state = _evidence(parts, STATE_SCOPE_PATTERNS)
    if state:
        return {
            "classification": "indirect",
            "confidence": "medium",
            "basis": state[0],
            "evidence": state[1],
            "reason": "Abrangência estadual explicitamente identificada, sem localização específica na capital.",
        }

    combined = " ".join(_plain(value) for _, value in parts)
    if re.search(r"\bsao paulo\b", combined):
        return {
            "classification": "needs_review",
            "confidence": "low",
            "basis": "combined_text",
            "evidence": "Menção a São Paulo sem qualificação territorial suficiente.",
            "reason": "É necessário distinguir município, Estado ou referência apenas institucional.",
        }

    return {
        "classification": "no_evidence",
        "confidence": "low",
        "basis": None,
        "evidence": None,
        "reason": "Não há evidência textual suficiente de abrangência territorial.",
    }


def classify_session_decisions(decisions: list[dict]) -> list[dict]:
    """Classifica cada matéria isoladamente; contexto de outra matéria não é transferido."""
    output = []
    for decision in decisions:
        row = dict(decision)
        proposals = []
        for proposal in decision.get("proposals", []):
            item = dict(proposal)
            # A descrição do ato só pode complementar a matéria quando há
            # uma única proposta vinculada; em votações englobadas, evitamos
            # transferir a localização de uma proposta para as demais.
            context = decision.get("description") if len(decision.get("proposals", [])) == 1 else ""
            item["territorial_impact"] = classify_territorial_impact({
                "description": context,
                "proposals": [proposal],
            })
            proposals.append(item)
        row["proposals"] = proposals
        row["territorial_impact"] = classify_territorial_impact(decision)
        output.append(row)
    return output
