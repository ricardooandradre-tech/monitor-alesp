#!/usr/bin/env python3
"""Gera um diário legislativo municipal sem filtros de relevância editorial.

Usa apenas os registros coletados em latest.json. Distingue votação efetiva,
resultado de deliberação e movimentação administrativa de tramitação.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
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


def deliberation_date(result: str) -> date | None:
    text = result or ""
    match = re.search(r"\bem\s+(\d{2}/\d{2}/\d{4})\b", text, re.I)
    if match:
        return parse_date(match.group(1))
    iso_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    return parse_date(iso_match.group(1)) if iso_match else None


def normalize_session_agenda(session: dict) -> dict:
    """Prefere a pauta estendida, que contém ementas, autores e fase de cada matéria."""
    normalized = dict(session)
    extended = session.get("extended_agenda") or {}
    data = extended.get("data") if isinstance(extended, dict) else None
    if not isinstance(data, dict):
        return normalized
    normalized["extended_agenda"] = {
        key: value for key, value in extended.items() if key != "data"
    }
    projects = data.get("projetos") or data.get("Projetos")
    if isinstance(projects, list):
        agenda = []
        for project in projects:
            if not isinstance(project, dict):
                continue
            authors = project.get("autores") or project.get("Autores") or []
            if isinstance(authors, dict):
                authors = authors.get("autor") or authors.get("Autor") or []
            names = [
                person.get("nome") or person.get("Nome")
                for person in authors
                if isinstance(person, dict) and (person.get("nome") or person.get("Nome"))
            ] if isinstance(authors, list) else []
            agenda.append({
                "key": project.get("chave") or project.get("Chave"),
                "type": project.get("tipo") or project.get("Tipo"),
                "number": str(project.get("numero") or project.get("Numero") or ""),
                "year": str(project.get("ano") or project.get("Ano") or ""),
                "ementa": project.get("ementa") or project.get("Ementa") or "",
                "plain_language_summary": simplify_ementa(project.get("ementa") or project.get("Ementa") or ""),
                "authors": names,
                "promovente": project.get("promovente") or project.get("Promovente"),
                "phase": project.get("fase") or project.get("Fase") or "",
                "phase_at_date": project.get("faseNaData") or project.get("FaseNaData") or "",
                "quorum": project.get("quorum") or project.get("Quorum") or "",
                "substitutes": project.get("substitutivos") or project.get("Substitutivos") or "",
            })
        normalized["agenda"] = agenda
        normalized["agenda_source"] = "pauta_estendida_oficial"
    normalized["session"] = data.get("sessao") or data.get("Sessao") or normalized.get("session")
    normalized["status"] = data.get("status") or data.get("Status") or normalized.get("status")
    normalized["speakers"] = data.get("oradores") or data.get("Oradores") or normalized.get("speakers")
    if (normalized.get("session") or "").strip().casefold() == "sessão não cadastrada":
        normalized["session_label"] = "Pauta plenária sem número de sessão cadastrado"
    else:
        normalized["session_label"] = normalized.get("session") or "Sessão sem identificação"
    return normalized


def simplify_ementa(value: str | None) -> str | None:
    """Paráfrase mecânica e conservadora do verbo inicial da ementa."""
    if not value:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    text = re.sub(r"\s+e dá outras providências\.?$", "", text, flags=re.I)
    rules = (
        (r"^fica denominada(?: como)?\s+", "Dá o nome de "),
        (r"^denomina\s+", "Dá nome a "),
        (r"^institui\s+", "Cria "),
        (r"^dispõe sobre\s+", "Define regras sobre "),
        (r"^altera\s+", "Muda "),
        (r"^autoriza\s+", "Permite "),
        (r"^estabelece\s+", "Define "),
        (r"^regulamenta\s+", "Regula "),
        (r"^revoga\s+", "Revoga "),
        (r"^inclui\s+", "Inclui "),
        (r"^concede\s+", "Concede "),
        (r"^proíbe\s+", "Proíbe "),
        (r"^cria\s+", "Cria "),
    )
    for pattern, replacement in rules:
        if re.search(pattern, text, re.I):
            text = re.sub(pattern, replacement, text, count=1, flags=re.I)
            return "Em linguagem simples: a proposta " + text[0].lower() + text[1:]
    return "Em linguagem simples: a proposta trata do seguinte tema — " + text


def build_daily_digest(report: dict, transcript_audit: dict | None = None) -> dict:
    """Agrupa todos os eventos/votos por data, sem filtros por tema ou autoria."""
    days: dict[str, dict] = defaultdict(lambda: {
        "votes": [], "sessions": [], "transcripts": [], "deliberations": [], "plenary_events": [],
        "appeals": [], "other_events": [], "committee_events": [],
        "committee_routings": [], "committee_opinions": [], "committee_deliberations": [],
        "published_opinions": [],
    })

    candidates = {
        item.get("app_id"): item
        for item in (report.get("vote_alert_candidates") or {}).get("records", [])
        if item.get("app_id")
    }

    if transcript_audit is None:
        transcript_path = ROOT / "data" / "camara" / "raw" / "spregistro_audit.json"
        transcript_audit = {}
        if transcript_path.exists():
            try:
                transcript_audit = json.loads(transcript_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                transcript_audit = {"records": [], "status": "parse_error"}
    for transcript in transcript_audit.get("records", []):
        transcript_date = parse_date(transcript.get("date"))
        if not transcript_date:
            continue
        days[transcript_date.isoformat()]["transcripts"].append({
            "date": transcript_date.isoformat(),
            "session": transcript.get("session"),
            "transcript_status": transcript.get("transcript_status"),
            "transcript_characters": transcript.get("transcript_characters"),
            "speakers": transcript.get("speakers") or [],
            "transcript_url": transcript.get("transcript_url"),
            "index_url": transcript.get("index_url"),
        })

    for status in (report.get("voting_audit") or {}).get("daily_status", []):
        status_date = parse_date(str(status.get("date") or "").replace("_", "/"))
        if status_date:
            days[status_date.isoformat()]["vote_source_status"] = status
    for source_name, source_status in (report.get("sources") or {}).items():
        if source_name.startswith("eventos_"):
            source_date = parse_date(source_name.removeprefix("eventos_"))
            if source_date:
                days[source_date.isoformat()]["event_source_status"] = source_status

    for session in report.get("recent_sessions", []):
        session_date = parse_date(session.get("date"))
        if not session_date:
            continue
        normalized_session = normalize_session_agenda(session)
        days[session_date.isoformat()]["sessions"].append({
            **normalized_session,
            "session_kind": "pauta oficial da sessão; status preservado como publicado pela Câmara",
        })

    for record in (report.get("voting_audit") or {}).get("records", []):
        event_date = parse_date(record.get("date")) or parse_date(record.get("index_date"))
        if not event_date:
            continue
        candidate = candidates.get(record.get("app_id"), {})
        identity = candidate.get("matter_identity") or {}
        votes = record.get("votes") or []
        vote = {
            "app_id": record.get("app_id"),
            "date": event_date.isoformat(),
            "title": record.get("title"),
            "matter": identity.get("label"),
            "ementa": candidate.get("ementa"),
            "plain_language_summary": simplify_ementa(candidate.get("ementa")),
            "authors": candidate.get("autores") or candidate.get("promovente"),
            "promovente": candidate.get("promovente"),
            "subscribers": candidate.get("subscritores") or [],
            "result": record.get("result"),
            "vote_type": record.get("vote_type"),
            "summary": record.get("summary") or {},
            "consistency_status": record.get("consistency_status"),
            "votes": votes,
            "source_url": record.get("url") or candidate.get("source_url"),
        }
        days[event_date.isoformat()]["votes"].append(vote)

    for date_text, audit in (report.get("event_audits") or {}).items():
        for category, records in (audit.get("categories") or {}).items():
            for record in records:
                recorded = parse_date(record.get("event_recorded_at")) or parse_date(date_text)
                if not recorded:
                    continue
                normalized = {
                    **record,
                    "recorded_date": recorded.isoformat(),
                    "date_semantics": "data do registro de tramitação; não comprova, isoladamente, a data da reunião ou votação",
                    "source_url": record.get("source_url"),
                }
                if category == "parecer_publicado":
                    days[recorded.isoformat()]["published_opinions"].append(normalized)
                elif category == "deliberacao_comissao_registrada":
                    days[recorded.isoformat()]["committee_events"].append(normalized)
                elif category == "recurso":
                    days[recorded.isoformat()]["appeals"].append(normalized)
                elif category in {"aprovacao_plenaria_registrada", "homenagem_aprovada"}:
                    days[recorded.isoformat()]["plenary_events"].append(normalized)
                else:
                    days[recorded.isoformat()]["other_events"].append(normalized)

    undated_committee_deliberations = []
    undated_committee_opinions = []
    undated_committee_routings = []
    for project in report.get("committee_activity_records", []):
        matter = f'{project.get("type", "")} {project.get("number", "")}/{project.get("year", "")}'.strip()
        project_context = {
            "matter": matter,
            "ementa": project.get("ementa"),
            "plain_language_summary": simplify_ementa(project.get("ementa")),
            "promovente": project.get("promovente"),
            "authors": project.get("authors") or [],
            "source_url": project.get("source_url"),
        }
        for assignment in project.get("committee_assignments", []):
            activity = {**project_context, **assignment}
            forwarding_date = parse_date(assignment.get("forwarding_date"))
            if forwarding_date:
                days[forwarding_date.isoformat()]["committee_routings"].append({
                    **activity, "date": forwarding_date.isoformat()
                })
            else:
                undated_committee_routings.append(activity)
            opinion_date = parse_date(assignment.get("opinion_date_metadata"))
            if opinion_date:
                days[opinion_date.isoformat()]["committee_opinions"].append({
                    **activity,
                    "date": opinion_date.isoformat(),
                    "note": "Data e conclusão extraídas dos metadados oficiais do parecer; não comprovam, isoladamente, reunião ou votação nominal.",
                })
            elif assignment.get("conclusion_metadata") or assignment.get("report_number"):
                undated_committee_opinions.append({
                    **activity,
                    "note": "Metadados de parecer sem data explícita; não foram atribuídos a um dia.",
                })
        for result in project.get("committee_deliberations", []):
            decision_date = deliberation_date(result) or parse_date(result)
            record = {**project_context, "result": result}
            if decision_date:
                days[decision_date.isoformat()]["committee_deliberations"].append({
                    **record, "date": decision_date.isoformat()
                })
            else:
                undated_committee_deliberations.append(record)


    for matter in (report.get("deliberation_audit") or {}).get("records", []):
        for result in matter.get("results") or []:
            decided = deliberation_date(result)
            if not decided:
                continue
            days[decided.isoformat()]["deliberations"].append({
                "matter": f'{matter.get("type", "")} {matter.get("number", "")}/{matter.get("year", "")}'.strip(),
                "result": result,
                "source_key": matter.get("key"),
            })

    start = parse_date(report.get("window_start"))
    end = parse_date(report.get("collected_at"))
    if start and end:
        cursor = start
        while cursor <= end:
            days.setdefault(cursor.isoformat(), {
                "votes": [], "sessions": [], "transcripts": [], "deliberations": [], "plenary_events": [],
                "appeals": [], "other_events": [], "committee_events": [],
                "committee_routings": [], "committee_opinions": [], "committee_deliberations": [],
                "published_opinions": [],
            })
            cursor += timedelta(days=1)

    for day_data in days.values():
        notes = []
        for session in day_data.get("sessions", []):
            if (str(session.get("status") or "").casefold() == "prevista"
                    and day_data.get("votes")):
                notes.append(
                    "A pauta consta como 'Prevista' no serviço de pautas, mas há votações "
                    "registradas na fonte de votações para a mesma data. As fontes foram "
                    "mantidas separadas; o status da sessão não foi inferido."
                )
        day_data["source_observations"] = list(dict.fromkeys(notes))

    ordered = {}
    for key in sorted(days):
        item = days[key]
        item["counts"] = {
            name: len(item[name])
            for name in ("votes", "sessions", "transcripts", "deliberations", "plenary_events", "appeals",
                         "other_events", "committee_events", "committee_routings",
                         "committee_opinions", "committee_deliberations", "published_opinions")
        }
        ordered[key] = item
    return {
        "generated_at": report.get("collected_at"),
        "scope": "Câmara Municipal de São Paulo — todas as matérias, sem filtro temático",
        "event_collection_window_start": report.get("window_start"),
        "session_collection_window_start": report.get("session_window_start"),
        "transcript_collection_window_start": transcript_audit.get("window_start"),
        "transcript_source_status": transcript_audit.get("sources", []),
        "historical_deliberations_included": True,
        "undated_committee_deliberations": undated_committee_deliberations,
        "undated_committee_opinions": undated_committee_opinions,
        "undated_committee_routings": undated_committee_routings,
        "days": ordered,
        "rules": [
            "Todas as matérias e votações coletadas são incluídas, independentemente de tema, autoria ou partido.",
            "Votações nominais exibem a lista individual e o placar; votações simbólicas não recebem votos individuais inventados.",
            "Deliberações são datadas pela data expressa no resultado oficial.",
            "Eventos de tramitação são identificados como registros administrativos, sem presumir que sejam a data da decisão.",
            "Ausência de registro em uma fonte não significa que não houve debate ou atividade legislativa.",
            "Notas taquigráficas são incluídas quando publicadas; trechos exibidos não substituem a transcrição integral.",
        ],
    }


def render_markdown(digest: dict) -> str:
    lines = [
        "# Diário legislativo — Câmara Municipal de São Paulo",
        "",
        f"Coleta: {digest.get('generated_at') or 'não informada'}",
        f"Janela dos eventos de tramitação: a partir de {digest.get('event_collection_window_start') or 'data não informada'}.",
        f"Janela de pautas plenárias: a partir de {digest.get('session_collection_window_start') or 'data não informada'}.",
        f"Janela de notas taquigráficas: a partir de {digest.get('transcript_collection_window_start') or 'data não informada'}.",
        "O histórico anual de deliberações pode conter decisões anteriores à janela de eventos.",
        "",
        "Todas as matérias são incluídas. Votos individuais aparecem somente quando a fonte oficial os publica.",
        "A paráfrase da ementa é automática e conservadora; a ementa oficial permanece disponível para conferência.",
        "",
    ]
    for day, data in digest.get("days", {}).items():
        lines.extend([f"## {day}", ""])
        if not any(data.get(k) for k in (
            "votes", "sessions", "transcripts", "deliberations", "plenary_events", "appeals",
            "other_events", "committee_events", "committee_routings",
            "committee_opinions", "committee_deliberations", "published_opinions",
            "vote_source_status", "event_source_status",
        )):
            lines.extend(["Nenhum registro localizado nas fontes consultadas.", ""])
            continue
        vote_status = data.get("vote_source_status")
        if vote_status:
            if vote_status.get("status") == "not_found":
                lines.append(
                    f"- **Fonte diária de votações:** arquivo não localizado (HTTP {vote_status.get('http_status') or 'sem código'}); "
                    "isso não comprova, isoladamente, que não houve votação."
                )
            else:
                lines.append(
                    f"- **Fonte diária de votações:** {vote_status.get('status')}; "
                    f"{vote_status.get('entries', 0)} registro(s) encontrados."
                )
            lines.append("")
        event_status = data.get("event_source_status")
        if event_status:
            lines.append(
                f"- **Fonte de eventos de tramitação:** {event_status.get('status')}; "
                f"{event_status.get('item_count', 0)} matéria(s) no arquivo diário."
            )
            lines.append("")
        for observation in data.get("source_observations", []):
            lines.extend(["**Observação de consistência entre fontes:** " + observation, ""])
        for transcript in data.get("transcripts", []):
            lines.extend([
                f"### Registro taquigráfico — {transcript.get('session') or 'sessão sem identificação'}",
                f"- **Status:** {transcript.get('transcript_status') or 'não informado'}",
                f"- **Participantes identificados no texto:** {', '.join(transcript.get('speakers') or []) or 'não extraídos'}",
                f"- **Extensão do registro:** {transcript.get('transcript_characters') or 'não informada'} caracteres; consulte a transcrição integral para ler as falas.",
            ])
            if transcript.get("transcript_url"):
                lines.append(f"- **Transcrição integral:** {transcript['transcript_url']}")
            lines.append("")

        for session in data.get("sessions", []):
            lines.extend([
                f"### Sessão plenária — {session.get('session_label') or session.get('session') or 'sessão sem identificação'}",
                "- **Tipo de registro:** pauta oficial da sessão; não é, por si só, prova de debate ou votação.",
                f"- **Status oficial:** {session.get('status') or 'não informado'}",
                f"- **Oradores previstos/registrados na pauta:** {session.get('speakers') or 'não informado'}",
                f"- **Matérias na pauta:** {len(session.get('agenda') or [])}",
            ])
            for agenda_item in session.get("agenda", []):
                identity = f"{agenda_item.get('type', '')} {agenda_item.get('number', '')}/{agenda_item.get('year', '')}".strip()
                lines.append(f"  - **{identity or 'Matéria sem identificação'}**")
                if agenda_item.get("plain_language_summary"):
                    lines.append(f"    Em linguagem simples: {agenda_item['plain_language_summary']}")
                if agenda_item.get("ementa"):
                    lines.append(f"    Ementa oficial: {agenda_item['ementa']}")
                if agenda_item.get("authors"):
                    lines.append("    Autoria: " + ", ".join(agenda_item["authors"]))
                if agenda_item.get("phase"):
                    lines.append(f"    Fase registrada: {agenda_item['phase']}")
                if agenda_item.get("phase_at_date"):
                    lines.append(f"    Fase na data da pauta: {agenda_item['phase_at_date']}")
                if agenda_item.get("quorum"):
                    lines.append(f"    Quórum: {agenda_item['quorum']}")
                if agenda_item.get("substitutes"):
                    lines.append(f"    Substitutivos: {agenda_item['substitutes']}")
            extended = session.get("extended_agenda") or {}
            if extended.get("status") == "error":
                lines.append("- Pauta estendida: falha de consulta; pauta básica preservada.")
            if session.get("source_url"):
                lines.append(f"- **Fonte da pauta:** {session['source_url']}")
            if extended.get("source_url"):
                lines.append(f"- **Fonte da pauta estendida:** {extended['source_url']}")
            lines.append("")

        for vote in data.get("votes", []):
            lines.extend([
                f"### {vote.get('matter') or vote.get('title') or 'Votação sem identificação'}",
                f"- **Tipo:** {'Nominal' if vote.get('vote_type') == 'nominal' else 'Simbólica'}",
                f"- **Resultado:** {vote.get('result') or 'não informado'}",
            ])
            if vote.get("plain_language_summary"):
                lines.append(f"- **Em linguagem simples:** {vote['plain_language_summary']}")
            if vote.get("ementa"):
                lines.append(f"- **Ementa oficial:** {vote['ementa']}")
            if vote.get("authors"):
                names = vote["authors"] if isinstance(vote["authors"], list) else [vote["authors"]]
                lines.append("- **Autores:** " + ", ".join(str(name) for name in names))
            if vote.get("promovente"):
                names = vote["promovente"] if isinstance(vote["promovente"], list) else [vote["promovente"]]
                lines.append("- **Promovente:** " + ", ".join(str(name) for name in names))
            if vote.get("subscribers"):
                lines.append("- **Subscritores:** " + ", ".join(str(name) for name in vote["subscribers"]))
            summary = vote.get("summary") or {}
            if summary:
                lines.append("- **Placar:** " + ", ".join(f"{k}: {v}" for k, v in summary.items()))
            if vote.get("vote_type") == "nominal":
                grouped = defaultdict(list)
                for voter in vote.get("votes", []):
                    grouped[voter.get("voto") or "Não informado"].append(voter.get("vereador", ""))
                for label in ("Sim", "Não", "Abstenção", "Ausente", "Obstrução"):
                    if grouped.get(label):
                        lines.append(f"- **{label}:** " + ", ".join(grouped[label]))
            if vote.get("consistency_status") not in (None, "match"):
                lines.append(f"- **Conferência do placar:** {vote.get('consistency_status')}")
            if vote.get("source_url"):
                lines.append(f"- **Fonte:** {vote['source_url']}")
            lines.append("")
        if data.get("committee_routings"):
            lines.extend(["### Encaminhamentos às comissões", ""])
            for item in data["committee_routings"]:
                lines.append(
                    f"- **{item.get('matter')}** — {item.get('commission_code') or item.get('commission')}; "
                    f"relator: {item.get('rapporteur') or 'não informado'}."
                )
                if item.get("plain_language_summary"):
                    lines.append(f"  Do que trata: {item['plain_language_summary']}")
                if item.get("source_url"):
                    lines.append(f"  Fonte: {item['source_url']}")
            lines.append("")
        if data.get("committee_opinions"):
            lines.extend(["### Pareceres registrados no cadastro das comissões", ""])
            for item in data["committee_opinions"]:
                lines.append(
                    f"- **{item.get('matter')}** — {item.get('commission_code') or item.get('commission')}; "
                    f"relator: {item.get('rapporteur') or 'não informado'}; "
                    f"conclusão: {item.get('conclusion_metadata') or 'não informada'}; "
                    f"parecer nº {item.get('report_number') or '?'} / {item.get('report_year') or '?'}."
                )
                if item.get("plain_language_summary"):
                    lines.append(f"  Do que trata: {item['plain_language_summary']}")
                lines.append(f"  Observação: {item['note']}")
                if item.get("source_url"):
                    lines.append(f"  Fonte: {item['source_url']}")
            lines.append("")
        if data.get("committee_deliberations"):
            lines.extend(["### Resultados de deliberação em comissão", ""])
            for item in data["committee_deliberations"]:
                lines.append(f"- **{item.get('matter')}** — {item.get('result')}")
                if item.get("plain_language_summary"):
                    lines.append(f"  Do que trata: {item['plain_language_summary']}")
                if item.get("source_url"):
                    lines.append(f"  Fonte: {item['source_url']}")
            lines.append("")

        for heading, key in (
            ("Deliberações registradas", "deliberations"),
            ("Aprovações plenárias registradas", "plenary_events"),
            ("Recursos", "appeals"),
            ("Movimentações em comissões", "committee_events"),
            ("Pareceres publicados", "published_opinions"),
            ("Outras movimentações", "other_events"),
        ):
            if data.get(key):
                lines.extend([f"### {heading}", ""])
                for item in data[key]:
                    if key == "deliberations":
                        lines.append(f"- **{item.get('matter')}** — {item.get('result')}")
                    else:
                        matter = f"{item.get('type')} {item.get('number')}/{item.get('year')}"
                        lines.append(f"- **{matter}** — {item.get('summary') or 'ementa não informada'} (registro em {item.get('recorded_date')})")
                    if item.get("description"):
                        lines.append(f"  Detalhe do evento: {item['description']}")
                    if item.get("source_url"):
                        lines.append(f"  Fonte: {item['source_url']}")
                lines.append("")
    undated = digest.get("undated_committee_deliberations", [])
    if undated:
        lines.extend(["## Deliberações de comissão sem data explícita", ""])
        lines.append("A fonte apresenta um resultado, mas não informa data individual da deliberação; por isso, ele não foi atribuído a um dia.")
        lines.append("")
        for item in undated:
            lines.append(f"- **{item.get('matter')}** — {item.get('result')}")
            if item.get("plain_language_summary"):
                lines.append(f"  Do que trata: {item['plain_language_summary']}")
            if item.get("source_url"):
                lines.append(f"  Fonte: {item['source_url']}")
        lines.append("")
    for heading, key, description in (
        ("Encaminhamentos às comissões sem data", "undated_committee_routings",
         "O serviço não forneceu data do encaminhamento."),
        ("Pareceres de comissão sem data", "undated_committee_opinions",
         "O serviço forneceu metadados do parecer, mas sem data explícita."),
    ):
        items = digest.get(key, [])
        if items:
            lines.extend([f"## {heading}", "", description, ""])
            for item in items:
                lines.append(
                    f"- **{item.get('matter') or item.get('type')}** — "
                    f"{item.get('commission_code') or item.get('commission') or 'comissão não identificada'}; "
                    f"{item.get('conclusion_metadata') or item.get('rapporteur') or 'detalhe não informado'}."
                )
                if item.get("source_url"):
                    lines.append(f"  Fonte: {item['source_url']}")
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
        "votes": sum(x["counts"]["votes"] for x in digest["days"].values()),
        "deliberations": sum(x["counts"]["deliberations"] for x in digest["days"].values()),
        "committee_events": sum(x["counts"]["committee_events"] for x in digest["days"].values()),
        "committee_routings": sum(x["counts"]["committee_routings"] for x in digest["days"].values()),
        "committee_opinions": sum(x["counts"]["committee_opinions"] for x in digest["days"].values()),
        "committee_deliberations": sum(x["counts"]["committee_deliberations"] for x in digest["days"].values()),
        "undated_committee_deliberations": len(digest["undated_committee_deliberations"]),
        "published_opinions": sum(x["counts"]["published_opinions"] for x in digest["days"].values()),
        "telegram_sent": False,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
