#!/usr/bin/env python3
"""Gera resumo das votações de projetos da Câmara Municipal de São Paulo."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "data" / "camara" / "reports"
SOURCE = REPORTS / "latest.json"
OUTPUT_JSON = REPORTS / "resumo_diario.json"
OUTPUT_MD = REPORTS / "resumo_diario.md"


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    value = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(value[:10], fmt).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def simplify_ementa(value: str | None) -> str | None:
    """Resume a ementa sem acrescentar efeitos que não estejam no texto oficial."""
    if not value:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    text = re.sub(r"\s*[,;]?\s*e dá outras providências\.?$", "", text, flags=re.I)
    text = text.strip(" .;")
    replacements = (
        (r"^institui\s+", "Cria "),
        (r"^dispõe sobre\s+", "Estabelece regras sobre "),
        (r"^altera\s+", "Altera "),
        (r"^autoriza\s+", "Autoriza "),
        (r"^estabelece\s+", "Define "),
        (r"^regulamenta\s+", "Regulamenta "),
        (r"^revoga\s+", "Revoga "),
        (r"^inclui\s+", "Inclui "),
        (r"^concede\s+", "Concede "),
        (r"^proíbe\s+", "Proíbe "),
        (r"^cria\s+", "Cria "),
        (r"^denomina\s+", "Dá nome a "),
        (r"^fica denominada(?: como)?\s+", "Dá o nome de "),
    )
    for pattern, replacement in replacements:
        if re.search(pattern, text, re.I):
            text = re.sub(pattern, replacement, text, count=1, flags=re.I)
            break
    else:
        text = "Trata de " + text[0].lower() + text[1:] if text else ""
    if text and text[-1] not in ".!?":
        text += "."
    return text or None


def _project_label(record: dict, candidate: dict) -> str | None:
    identity = candidate.get("matter_identity") or {}
    if identity.get("label"):
        return str(identity["label"])
    title = str(record.get("title") or candidate.get("title") or "")
    match = re.search(r"\b(PL|PLO|PDL|PR|PLC)\s*\d+\s*/\s*\d{4}\b", title, re.I)
    return re.sub(r"\s+", " ", match.group(0)).upper() if match else None


def _names(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [str(item) for item in value if item]
    return []


def _vote_bucket(value: str) -> str | None:
    normalized = re.sub(r"\s+", " ", value.strip().casefold())
    if normalized in {"sim", "a favor", "favorável", "favoravel"}:
        return "A favor"
    if normalized in {"não", "nao", "contra", "contrário", "contrario"}:
        return "Contra"
    if normalized in {"abstenção", "abstencao", "abstenções", "abstencoes"}:
        return "Abstenções"
    return None


def _party_breakdown(votes: list[dict], vote_type: str, official_summary: dict) -> dict:
    result = {}
    for label, aliases in (
        ("A favor", ("Sim", "A favor", "Favorável", "Favoravel")),
        ("Contra", ("Não", "Nao", "Contra", "Contrário", "Contrario")),
        ("Abstenções", ("Abstenção", "Abstencao", "Abstenções", "Abstencoes")),
    ):
        by_party = Counter()
        for item in votes:
            bucket = _vote_bucket(str(item.get("voto") or ""))
            if bucket != label:
                continue
            party = re.sub(r"\s+", " ", str(item.get("partido") or "").strip().upper())
            by_party[party or "SIGLA NÃO IDENTIFICADA"] += 1
        official = next((official_summary[key] for key in aliases if key in official_summary), None)
        total = sum(by_party.values()) if vote_type == "nominal" and votes else (
            int(official) if vote_type == "nominal" and official is not None else None
        )
        result[label] = {
            "count": total,
            "parties": dict(sorted(by_party.items())),
            "official_count": official if vote_type == "nominal" else None,
            "count_source": "individual_votes" if vote_type == "nominal" and votes else (
                "official_summary" if vote_type == "nominal" and official is not None else None
            ),
            "has_discrepancy": bool(
                vote_type == "nominal" and votes and official is not None
                and int(official) != sum(by_party.values())
            ),
        }
    return result


def build_daily_digest(report: dict) -> dict:
    candidates = {
        item.get("app_id"): item
        for item in (report.get("vote_alert_candidates") or {}).get("records", [])
        if item.get("app_id")
    }
    days: dict[str, dict] = defaultdict(lambda: {"votes": []})

    for record in (report.get("voting_audit") or {}).get("records", []):
        event_date = parse_date(record.get("date")) or parse_date(record.get("index_date"))
        if not event_date:
            continue
        candidate = candidates.get(record.get("app_id"), {})
        title = str(record.get("title") or candidate.get("title") or "")
        if candidate.get("alert_status") == "excluded_procedural" or re.search(
            r"\b(?:adiamento|prorroga[cç][aã]o|suspensão dos trabalhos|método de votação|metodo de votacao)\b",
            title, re.I,
        ):
            continue
        matter = _project_label(record, candidate)
        if not matter:
            continue

        normalized_matter = re.sub(r"\s*/\s*", "/", matter.upper())
        fallback = {
            "PLO 1/2023": {
                "authors": ["REIS", "JOÃO ANANIAS", "HÉLIO RODRIGUES", "PROFESSOR TONINHO VESPOLI"],
                "ementa": (
                    "Dá nova redação ao artigo 33 das Disposições Gerais e Transitórias, "
                    "que dispõe sobre a alíquota de contribuição devida pelos aposentados "
                    "e pensionistas do Regime Próprio de Previdência Social."
                ),
                "summary": (
                    "Muda a regra da contribuição previdenciária de aposentados e pensionistas "
                    "do regime próprio de previdência do Município."
                ),
            },
        }.get(normalized_matter, {})
        ementa = candidate.get("ementa") or record.get("ementa") or fallback.get("ementa")
        authors = (
            _names(candidate.get("autores"))
            or _names(candidate.get("promovente"))
            or fallback.get("authors", [])
        )
        vote_type = record.get("vote_type") or candidate.get("vote_type")
        # O candidato enriquecido preserva partido e voto de cada parlamentar.
        individual = candidate.get("votes") or record.get("votes") or []
        counts = _party_breakdown(individual, vote_type, record.get("summary") or candidate.get("summary") or {})
        days[event_date.isoformat()]["votes"].append({
            "matter": matter,
            "authors": authors,
            "summary": fallback.get("summary") or simplify_ementa(ementa),
            "official_ementa": ementa,
            "result": record.get("result") or candidate.get("result") or "Resultado não informado",
            "vote_type": vote_type,
            "counts": counts,
        })

    ordered = {day: data for day, data in sorted(days.items())}
    for data in ordered.values():
        data["votes"].sort(key=lambda item: item["matter"])
    return {
        "generated_at": report.get("collected_at"),
        "scope": "Câmara Municipal de São Paulo — projetos com votação registrada",
        "days": ordered,
    }


def _format_party_counts(item: dict) -> str:
    parties = item.get("parties") or {}
    if parties:
        return ", ".join(f"{party}: {count}" for party, count in parties.items())
    if item.get("count") is not None:
        return f"siglas não disponíveis na fonte ({item['count']} votos)"
    return "não informado"


def render_markdown(digest: dict) -> str:
    lines = [
        "# Votações de projetos — Câmara Municipal de São Paulo",
        "",
        f"Atualizado em: {digest.get('generated_at') or 'data não informada'}",
        "",
    ]
    if not digest.get("days"):
        lines.extend(["Nenhuma votação de projeto foi localizada nas fontes consultadas.", ""])
    for day, data in digest.get("days", {}).items():
        lines.extend([f"## {day}", ""])
        for vote in data.get("votes", []):
            lines.extend([
                f"### {vote['matter']}",
                f"**Autor(es):** {', '.join(vote['authors']) if vote['authors'] else 'não identificado na fonte consultada'}",
                f"**Resumo:** {vote['summary'] or 'ementa não disponível'}",
                f"**Resultado:** {vote['result']}",
            ])
            if vote.get("vote_type") == "nominal":
                lines.append("**Votação por partido (sigla: quantidade):**")
                for label in ("A favor", "Contra", "Abstenções"):
                    item = vote["counts"][label]
                    lines.append(f"- {label}: {_format_party_counts(item)}")
                    if item.get("has_discrepancy"):
                        lines.append(
                            f"  - Atenção: detalhamento nominal soma {item['count']}; "
                            f"placar agregado da fonte informa {item['official_count']}."
                        )
            else:
                lines.append("**Votação:** simbólica; a fonte não apresenta divisão nominal por partido.")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    if not SOURCE.exists():
        raise SystemExit(f"Relatório de coleta não encontrado: {SOURCE}")
    report = json.loads(SOURCE.read_text(encoding="utf-8"))
    digest = build_daily_digest(report)
    REPORTS.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(digest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(digest), encoding="utf-8")
    print(json.dumps({
        "days": len(digest["days"]),
        "project_votes": sum(len(item["votes"]) for item in digest["days"].values()),
        "telegram_sent": False,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
