#!/usr/bin/env python3
"""Coleta exploratória dos dados legislativos oficiais da Câmara Municipal de SP.

Esta primeira etapa valida os serviços e seus formatos. Não envia alertas ao
Telegram até que datas, resultados e identificadores sejam validados.
"""
from __future__ import annotations

import json
import os
import tempfile
import re
import html
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = "https://splegisws.saopaulo.sp.leg.br/ws/ws2.asmx"
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "camara" / "raw"
REPORTS = ROOT / "data" / "camara" / "reports"
STATE_DIR = ROOT / "data" / "camara" / "state"
TRACKING_STATE_PATH = STATE_DIR / "tracked_matters.json"
TZ = ZoneInfo("America/Sao_Paulo")
HEADERS = {"User-Agent": "Monitor-Legislativo-SP/0.1 (public-interest open-data monitor)"}


def fetch_xml(method: str, params: dict[str, str]) -> bytes:
    query = urllib.parse.urlencode(params)
    url = f"{BASE}/{method}?{query}"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=90) as response:
        payload = response.read()
    if not payload:
        raise RuntimeError(f"{method}: resposta vazia")
    ET.fromstring(payload)
    return payload

def fetch_payload(method: str, params: dict[str, str]) -> bytes:
    """Obtém a resposta sem presumir XML: operações com sufixo JSON retornam JSON."""
    query = urllib.parse.urlencode(params)
    url = f"{BASE}/{method}?{query}"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=90) as response:
        payload = response.read()
    if not payload:
        raise RuntimeError(f"{method}: resposta vazia")
    return payload


def inspect_structured_payload(payload: bytes) -> dict:
    """Registra tipo e amostra sem classificar eventos antes de validar o esquema."""
    text = payload.decode("utf-8-sig", errors="replace").strip()
    try:
        data = json.loads(text)
        if isinstance(data, list):
            sample = data[:2]
            count = len(data)
        elif isinstance(data, dict):
            sample = data
            count = len(data)
        else:
            sample = data
            count = None
        return {"format": "json", "top_level_type": type(data).__name__,
                "item_count": count, "sample": sample}
    except json.JSONDecodeError:
        root = ET.fromstring(payload)
        nodes = list(root)
        return {"format": "xml", "root": local_name(root.tag),
                "child_count": len(nodes),
                "sample_xml": ET.tostring(nodes[0], encoding="unicode")[:8000] if nodes
                else ET.tostring(root, encoding="unicode")[:8000]}


def audit_deliberations(payload: bytes) -> dict:
    data = json.loads(payload.decode("utf-8-sig"))
    records = data if isinstance(data, list) else []
    outcomes = {}
    normalized = []
    for item in records:
        results = item.get("deliberacoes") or []
        result_texts = []
        for result in results:
            value = str(result.get("resultado", "") if isinstance(result, dict) else result).strip()
            if not value:
                continue
            result_texts.append(value)
            key = value.split(" - ", 1)[0].strip()
            outcomes[key] = outcomes.get(key, 0) + 1
        if result_texts:
            normalized.append({
                "key": str(item.get("chave", "")),
                "type": str(item.get("tipo", "")),
                "number": str(item.get("numero", "")),
                "year": str(item.get("ano", "")),
                "reading": str(item.get("leitura", "")),
                "results": result_texts,
            })
    return {
        "projects_with_results": len(normalized),
        "result_count": sum(len(x["results"]) for x in normalized),
        "outcomes": outcomes,
        "records": normalized,
    }


def classify_event(matter: dict, description: str) -> str:
    """Classifica pelo motivo explícito do evento, sem inferir votação nominal."""
    normalized = re.sub(r"\s+", " ", description).strip().casefold()
    summary = str(matter.get("Ementa", "")).casefold()
    kind = str(matter.get("Sigla", "")).upper()

    if "recurso contra deliberação das comissões" in normalized:
        return "recurso"
    if "com pareceres publicados" in normalized:
        return "parecer_publicado"
    if "projeto aprovado em plenário" in normalized:
        if kind == "PDL" and re.search(
            r"medalha anchieta|salva de prata|diploma de gratidão|concede a honraria|outorga da medalha",
            summary,
        ):
            return "homenagem_aprovada"
        return "aprovacao_plenaria_registrada"
    if "deliberação pelas comissões" in normalized:
        return "deliberacao_comissao_registrada"
    return "outro"


def audit_events(payload: bytes) -> dict:
    data = json.loads(payload.decode("utf-8-sig"))
    matters = data if isinstance(data, list) else []
    categories = {
        "aprovacao_plenaria_registrada": [],
        "homenagem_aprovada": [],
        "parecer_publicado": [],
        "deliberacao_comissao_registrada": [],
        "recurso": [],
        "outro": [],
    }
    for matter in matters:
        for event in matter.get("Eventos") or []:
            description = str(event.get("Descricao", "")).strip()
            category = classify_event(matter, description)
            record = {
                "type": str(matter.get("Sigla", "")),
                "number": str(matter.get("Numero", "")),
                "year": str(matter.get("Ano", "")),
                "summary": str(matter.get("Ementa", ""))[:500],
                # Data do evento de tramitação no SPLegis; não equivale à data da votação.
                "event_recorded_at": str(event.get("Data", "")),
                "decision_date": None,
                "description": description,
                "category": category,
                "source_url": (
                    f"{BASE}/MateriasEventosJSON?"
                    f"{urllib.parse.urlencode({'dataPesquisa': str(event.get('Data', ''))[:10]})}"
                ),
            }
            # Preserva também os eventos sem classificação específica: o diário
            # municipal deve ser abrangente, não um recorte editorial.
            categories[category].append(record)

    counts = {name: len(records) for name, records in categories.items()}
    return {
        "matters": len(matters),
        "classified_events": sum(counts.values()),
        "counts": counts,
        "categories": categories,
        "classification_notes": {
            "aprovacao_plenaria_registrada": "O evento de tramitação registra aprovação em plenário. event_recorded_at é a data do registro administrativo; decision_date permanece nula até confirmação por pauta, votação ou histórico oficial.",
            "homenagem_aprovada": "PDL com ementa de honraria; separado das matérias de conteúdo geral.",
            "parecer_publicado": "Publicação de pareceres, sem presumir aprovação da matéria.",
            "deliberacao_comissao_registrada": "O evento de tramitação registra movimentação com motivo genérico de deliberação pelas comissões. event_recorded_at não comprova a data da reunião nem seu resultado; exige confirmação em pauta, certidão ou parecer.",
            "recurso": "Recurso contra deliberação anterior; não é uma nova deliberação.",
        },
    }

def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def child_text(node: ET.Element, name: str) -> str:
    for child in list(node):
        if local_name(child.tag).lower() == name.lower():
            return (child.text or "").strip()
    return ""


def parse_sessions(payload: bytes, cutoff, today) -> list[dict]:
    root = ET.fromstring(payload)
    items = []
    for node in root.iter():
        if local_name(node.tag).lower() not in {"pauta", "pautaplenaria"}:
            continue
        date_text = child_text(node, "Data")
        parsed = None
        if date_text:
            try:
                parsed = datetime.fromisoformat(date_text.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=TZ)
                parsed = parsed.astimezone(TZ).date()
            except ValueError:
                try:
                    parsed = datetime.strptime(date_text[:10], "%Y-%m-%d").date()
                except ValueError:
                    pass
        if parsed and cutoff <= parsed <= today:
            agenda = []
            projects_node = next(
                (child for child in list(node)
                 if local_name(child.tag).lower() == "projetos"),
                None,
            )
            if projects_node is not None:
                for project in list(projects_node):
                    if local_name(project.tag).lower() != "projeto":
                        continue
                    agenda.append({
                        "key": child_text(project, "Chave"),
                        "type": child_text(project, "Tipo"),
                        "number": child_text(project, "Numero"),
                        "year": child_text(project, "Ano"),
                        "ementa": child_text(project, "Ementa"),
                        "promovente": child_text(project, "Promovente"),
                        "phase": child_text(project, "Fase"),
                        "reason": child_text(project, "Motivo"),
                    })
            items.append({
                "key": child_text(node, "Chave"),
                "session": child_text(node, "Sessao"),
                "date": parsed.isoformat(),
                "status": child_text(node, "Status"),
                "speakers": child_text(node, "Oradores"),
                "agenda": agenda,
                "source_url": f"{BASE}/PautasSessoesPlenariasJSON?Ano={today.year}",
            })
    # Remove duplicidades ocasionadas por elementos XML aninhados.
    unique = {x["key"] or f'{x["date"]}:{x["session"]}': x for x in items}
    return sorted(unique.values(), key=lambda x: (x["date"], x["session"]))


def fetch_extended_session_agenda(session_key: str) -> dict:
    """Obtém a pauta estendida oficial: promoventes, ementas, fase e quórum."""
    payload = fetch_payload("PautaEstendidaSessaoPlenariaJSON", {"Chave": session_key})
    raw = payload.decode("utf-8-sig", errors="replace").strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = xml_to_data(ET.fromstring(payload))
    return {
        "status": "ok",
        "data": data,
        "source_url": f"{BASE}/PautaEstendidaSessaoPlenariaJSON?Chave={urllib.parse.quote(str(session_key))}",
    }


def xml_to_data(node: ET.Element):
    children = list(node)
    if not children:
        return (node.text or "").strip()
    result = {}
    for child in children:
        key = local_name(child.tag)
        value = xml_to_data(child)
        if key in result:
            if not isinstance(result[key], list):
                result[key] = [result[key]]
            result[key].append(value)
        else:
            result[key] = value
    return result


def extract_committee_report_metadata(node: ET.Element) -> list[dict]:
    """Extrai metadados aninhados de relatoria/parecer sem presumir votação."""
    results = []
    seen = set()
    # No XML do serviço, Comissoes fica aninhado em
    # Encaminhamentos/Encaminhamento, não diretamente em Projeto.
    for commissions_node in node.iter():
        if local_name(commissions_node.tag).lower() != "comissoes":
            continue
        for commission in list(commissions_node):
            if local_name(commission.tag).lower() != "comissao":
                continue
            report_node = next(
                (child for child in list(commission)
                 if local_name(child.tag).lower() == "relatorio"),
                None,
            )
            item = {
                "commission": child_text(commission, "NomeCompleto")
                    or child_text(commission, "Nome"),
                "commission_code": child_text(commission, "Nome") or None,
                "rapporteur": child_text(commission, "Relator") or None,
                "data_parecer_metadata": child_text(commission, "DataParecer") or None,
                "conclusion_metadata": child_text(commission, "Conclusao") or None,
                "report_number": child_text(report_node, "Numero") if report_node is not None else None,
                "report_year": child_text(report_node, "Ano") if report_node is not None else None,
                "verification_status": "metadata_only",
                "decision_date": None,
                "verification_note": (
                    "Metadados do serviço de reuniões; não comprovam, isoladamente, "
                    "reunião, deliberação, publicação ou resultado de votação."
                ),
            }
            identity = (item["commission_code"], item["report_number"], item["report_year"])
            if identity not in seen:
                seen.add(identity)
                results.append(item)
    return results

def audit_committee_metadata(records: list[dict]) -> dict:
    """Aponta metadados repetidos que exigem validação documental independente."""
    grouped = {}
    total = 0
    for matter in records:
        identity = f'{matter.get("type", "")} {matter.get("number", "")}/{matter.get("year", "")}'
        for item in matter.get("committee_report_metadata", []):
            total += 1
            date_value = item.get("data_parecer_metadata")
            commission = item.get("commission_code") or item.get("commission") or "?"
            if not date_value:
                continue
            key = (commission, date_value)
            grouped.setdefault(key, []).append({
                "matter": identity,
                "report_number": item.get("report_number"),
                "report_year": item.get("report_year"),
                "conclusion": item.get("conclusion_metadata"),
            })
    shared = []
    for (commission, date_value), matters in sorted(grouped.items()):
        if len(matters) > 1:
            shared.append({
                "commission": commission,
                "shared_metadata_datetime": date_value,
                "matter_count": len(matters),
                "matters": matters,
                "warning": (
                    "Data/horário repetidos em múltiplas matérias; pode ser lote cadastral. "
                    "Não comprova reunião ou votação conjunta."
                ),
            })
    return {
        "metadata_records": total,
        "shared_timestamps": shared,
        "note": "Auditoria de consistência dos metadados; coincidência temporal não é prova de deliberação.",
    }


def extract_committee_activity(payload: bytes, source_url: str | None = None) -> list[dict]:
    """Extrai matérias, encaminhamentos, pareceres e deliberações do serviço oficial."""
    root = ET.fromstring(payload)
    records = []
    for node in root.iter():
        if local_name(node.tag).lower() != "projeto":
            continue
        promovente_node = next(
            (child for child in list(node)
             if local_name(child.tag).lower() == "promovente"),
            None,
        )
        matter = {
            "type": child_text(node, "Tipo"),
            "number": child_text(node, "Numero"),
            "year": child_text(node, "Ano"),
            "key": child_text(node, "Chave"),
            "ementa": child_text(node, "Ementa"),
            "promovente": child_text(promovente_node, "Nome") if promovente_node is not None else "",
            "authors": [],
            "subscribers": [],
            "phase": child_text(node, "Fase"),
            "quorum": child_text(node, "Quorum"),
            "substitutes": child_text(node, "Substitutivos"),
            "source_url": source_url,
        }
        for field, target in (("Autores", "authors"), ("Subscritores", "subscribers")):
            container = next(
                (child for child in list(node)
                 if local_name(child.tag).lower() == field.casefold()),
                None,
            )
            if container is not None:
                for person in list(container):
                    name = child_text(person, "Nome")
                    if name and name not in matter[target]:
                        matter[target].append(name)

        assignments = []
        for forwarding in list(node):
            if local_name(forwarding.tag).lower() != "encaminhamentos":
                continue
            for entry in list(forwarding):
                if local_name(entry.tag).lower() != "encaminhamento":
                    continue
                forwarding_date = child_text(entry, "Data")
                sequence = child_text(entry, "Sequencia")
                for commissions_node in list(entry):
                    if local_name(commissions_node.tag).lower() != "comissoes":
                        continue
                    for commission in list(commissions_node):
                        if local_name(commission.tag).lower() != "comissao":
                            continue
                        report_node = next(
                            (child for child in list(commission)
                             if local_name(child.tag).lower() == "relatorio"),
                            None,
                        )
                        assignments.append({
                            "forwarding_sequence": sequence or None,
                            "forwarding_date": forwarding_date or None,
                            "commission": child_text(commission, "NomeCompleto")
                                or child_text(commission, "Nome"),
                            "commission_code": child_text(commission, "Nome") or None,
                            "rapporteur": child_text(commission, "Relator") or None,
                            "report_number": child_text(report_node, "Numero")
                                if report_node is not None else None,
                            "report_year": child_text(report_node, "Ano")
                                if report_node is not None else None,
                            "opinion_date_metadata": child_text(commission, "DataParecer") or None,
                            "conclusion_metadata": child_text(commission, "Conclusao") or None,
                            "evidence_status": "official_metadata_only",
                        })
        deliberations = []
        deliberations_node = next(
            (child for child in list(node)
             if local_name(child.tag).lower() == "deliberacoes"),
            None,
        )
        if deliberations_node is not None:
            for decision in list(deliberations_node):
                if local_name(decision.tag).lower() == "deliberacao":
                    result = child_text(decision, "Resultado")
                    if result:
                        deliberations.append(result)
        tramitations = []
        tramitations_node = next(
            (child for child in list(node)
             if local_name(child.tag).lower() == "tramitacoes"),
            None,
        )
        if tramitations_node is not None:
            for item in list(tramitations_node):
                if local_name(item.tag).lower() == "tramitacao":
                    tramitations.append({
                        "area": child_text(item, "Area"),
                        "entry": child_text(item, "Entrada"),
                        "exit": child_text(item, "Saida"),
                    })
        matter["committee_assignments"] = assignments
        matter["committee_deliberations"] = deliberations
        matter["tramitations"] = tramitations
        records.append(matter)
    return records


def summarize_projects(payload: bytes) -> dict:
    root = ET.fromstring(payload)
    projects = [node for node in root.iter() if local_name(node.tag).lower() == "projeto"]
    samples = []
    schema = []
    for node in projects[:3]:
        schema.append({"tag": local_name(node.tag), "attributes": dict(node.attrib), "children": [local_name(ch.tag) for ch in list(node)], "xml_sample": ET.tostring(node, encoding="unicode")[:5000]})
    for node in projects[:5]:
        samples.append({
            "type": child_text(node, "Tipo"),
            "number": child_text(node, "Numero"),
            "year": child_text(node, "Ano"),
            "key": child_text(node, "Chave"),
            "summary": child_text(node, "Ementa")[:500],
            "phase": child_text(node, "Fase"),
            "phase_at_date": child_text(node, "FaseNaData"),
            "deliberations": [
                (child.text or "").strip()
                for parent in list(node)
                if local_name(parent.tag).lower() == "deliberacoes"
                for child in list(parent)
                if local_name(child.tag).lower() == "deliberacao"
            ],
        })
    return {"project_count": len(projects), "samples": samples, "schema": schema}


def recursive_find(value, wanted):
    """Busca uma chave em respostas JSON encapsuladas."""
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).casefold() == wanted.casefold() and item not in (None, ""):
                return item
        for item in value.values():
            found = recursive_find(item, wanted)
            if found not in (None, ""):
                return found
    elif isinstance(value, list):
        for item in value:
            found = recursive_find(item, wanted)
            if found not in (None, ""):
                return found
    return None


def fetch_matter_summary(matter_type: str, number: str, year: str) -> dict:
    """Obtém ementa e promovente pelo serviço oficial ProjetoResumoJSON."""
    payload = fetch_payload("ProjetoResumoJSON", {
        "ano": year, "tipo": matter_type, "numero": number
    })
    text = payload.decode("utf-8-sig", errors="replace").strip()
    try:
        data = json.loads(text)
        summary = recursive_find(data, "Ementa")
        sponsor = recursive_find(data, "Promovente")
        if isinstance(sponsor, dict):
            sponsor = sponsor.get("Nome") or sponsor.get("nome")
        return {
            "status": "ok" if summary else "missing_summary",
            "ementa": str(summary).strip() if summary else None,
            "promovente": str(sponsor).strip() if sponsor else None,
            "source": f"{BASE}/ProjetoResumoJSON?{urllib.parse.urlencode({'ano': year, 'tipo': matter_type, 'numero': number})}",
        }
    except json.JSONDecodeError:
        try:
            root = ET.fromstring(payload)
            summary = next((n.text or "" for n in root.iter()
                            if local_name(n.tag).lower() == "ementa"), "").strip()
            sponsor_node = next((n for n in root.iter()
                                 if local_name(n.tag).lower() == "promovente"), None)
            sponsor = child_text(sponsor_node, "Nome") if sponsor_node is not None else ""
            return {
                "status": "ok" if summary else "missing_summary",
                "ementa": summary or None,
                "promovente": sponsor or None,
                "source": f"{BASE}/ProjetoResumoJSON?{urllib.parse.urlencode({'ano': year, 'tipo': matter_type, 'numero': number})}",
            }
        except ET.ParseError as exc:
            return {"status": "parse_error", "error": str(exc)}


def _case_value(mapping: dict, name: str):
    return next((value for key, value in mapping.items()
                 if str(key).casefold() == name.casefold()), None)


def _walk_dicts(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)


def _extract_person_names(value) -> list[str]:
    names = []
    if isinstance(value, dict):
        name = _case_value(value, "Nome") or _case_value(value, "nome")
        if isinstance(name, str) and name.strip():
            names.append(name.strip())
        else:
            for child in value.values():
                names.extend(_extract_person_names(child))
    elif isinstance(value, list):
        for child in value:
            names.extend(_extract_person_names(child))
    elif isinstance(value, str) and value.strip():
        names.append(value.strip())
    return list(dict.fromkeys(names))


def fetch_matter_authorship(matter_type: str, number: str, year: str) -> dict:
    """Obtém promovente, autores e subscritores no serviço oficial ProjetosAutoresJSON."""
    payload = fetch_payload("ProjetosAutoresJSON", {
        "ano": year, "tipo": matter_type, "numero": number
    })
    raw = payload.decode("utf-8-sig", errors="replace").strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = xml_to_data(ET.fromstring(payload))

    matched = None
    for item in _walk_dicts(data):
        item_type = _case_value(item, "Tipo")
        item_number = _case_value(item, "Numero")
        item_year = _case_value(item, "Ano")
        if (str(item_type or "").upper() == matter_type.upper()
                and str(item_number or "") == str(number)
                and str(item_year or "") == str(year)):
            matched = item
            break
    if matched is None:
        return {"status": "not_found", "promovente": [], "authors": [], "subscribers": []}

    promovente = _extract_person_names(_case_value(matched, "Promovente"))
    authors = _extract_person_names(_case_value(matched, "Autores"))
    subscribers = _extract_person_names(_case_value(matched, "Subscritores"))
    return {
        "status": "ok" if promovente or authors or subscribers else "no_names_found",
        "promovente": promovente,
        "authors": authors,
        "subscribers": subscribers,
        "source": f"{BASE}/ProjetosAutoresJSON?{urllib.parse.urlencode({'ano': year, 'tipo': matter_type, 'numero': number})}",
    }


def fetch_splegis_voting_modes(matter_type: str, number: str, year: str) -> dict:
    """Consulta o histórico oficial de votações da matéria no SPLegis."""
    # Códigos de tipo confirmados em páginas oficiais do SPLegis:
    # PL=1 e PLO=4. Outros tipos permanecem bloqueados até validação.
    type_codes = {"PL": "1", "PLO": "4"}
    type_code = type_codes.get(matter_type)
    if not type_code:
        return {"status": "unsupported_type", "modes": []}
    params = urllib.parse.urlencode({
        "ano": year, "comissao": "", "numero": number, "tipo": type_code
    })
    url = "https://splegisconsulta.saopaulo.sp.leg.br/Pesquisa/DetailsMateriaTramitacaoLegislativa?" + params
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=90) as response:
        page = response.read().decode("utf-8-sig", errors="replace")
    visible = html.unescape(re.sub(r"<[^>]+>", " ", page))
    visible = re.sub(r"\s+", " ", visible)
    modes = []
    pattern = re.compile(
        r"Aprovado em\s+([123]ª)\s+Discussão na\s+(\d+)SE\s+\((\d{2}/\d{2}/\d{4})\).*?Votação\s+(Nominal|Simbólica)",
        re.I,
    )
    for match in pattern.finditer(visible):
        modes.append({
            "discussion": match.group(1),
            "session": match.group(2),
            "date": match.group(3),
            "vote_type": "nominal" if match.group(4).casefold() == "nominal" else "symbolic",
        })
    return {"status": "ok" if modes else "no_mode_found", "modes": modes, "source": url}


def validate_candidate_vote_type(candidate: dict, cache: dict) -> None:
    """Compara o tipo indicado pelo índice diário com o histórico SPLegis."""
    identity = candidate.get("matter_identity") or {}
    if not identity:
        candidate["vote_type_validation_status"] = "missing_matter_identity"
        return
    key = (identity.get("type"), identity.get("number"), identity.get("year"))
    if key not in cache:
        try:
            cache[key] = fetch_splegis_voting_modes(*key)
        except Exception as exc:
            cache[key] = {"status": "fetch_error", "error": str(exc), "modes": []}
    official = cache[key]
    candidate["official_voting_modes"] = official.get("modes", [])
    candidate["official_voting_source"] = official.get("source")
    candidate["official_voting_lookup_status"] = official.get("status")
    parts = str(candidate.get("app_id") or "").split("-")
    index_type = "nominal" if parts and parts[0].casefold() == "nominal" else "symbolic"
    candidate["index_vote_type"] = index_type
    date_text = str(candidate.get("date") or "")
    if not re.fullmatch(r"\d{2}/\d{2}/\d{4}", date_text):
        date_text = ""
    session = parts[3] if len(parts) >= 5 else ""
    matched = [item for item in official.get("modes", [])
               if item.get("date") == date_text and item.get("session") == session]
    # SPLegis pode repetir o mesmo evento no histórico. Remover apenas
    # duplicatas exatas; tipos distintos para a mesma sessão/data são conflito.
    unique = {
        (item.get("discussion"), item.get("session"), item.get("date"), item.get("vote_type"))
        for item in matched
    }
    matched = [
        {"discussion": phase, "session": sess, "date": day, "vote_type": mode}
        for phase, sess, day, mode in sorted(unique)
    ]
    candidate["official_voting_modes_for_event"] = matched
    if not matched:
        candidate["vote_type_validation_status"] = "unverified"
        return
    official_types = {item["vote_type"] for item in matched}
    if len(official_types) > 1:
        candidate["vote_type_validation_status"] = "source_conflict"
        return
    candidate["official_vote_type"] = next(iter(official_types))
    candidate["official_vote_phase"] = ", ".join(sorted({item["discussion"] for item in matched}))
    candidate["vote_type_validation_status"] = (
        "match" if candidate["official_vote_type"] == index_type else "source_conflict"
    )


def record_official_daily_vote_type(candidate: dict) -> None:
    """Usa a classificação do índice diário oficial, sem cruzar histórico de outras fases."""
    vote_type = str(candidate.get("vote_type") or "").casefold()
    if vote_type not in {"nominal", "symbolic"}:
        parts = str(candidate.get("app_id") or "").split("-")
        vote_type = "nominal" if parts and parts[0].casefold() == "nominal" else "symbolic"
    candidate["index_vote_type"] = vote_type
    candidate["official_vote_type"] = vote_type
    candidate["official_voting_lookup_status"] = "daily_official_index"
    candidate["official_voting_source"] = candidate.get("source_url")
    candidate["vote_type_validation_status"] = "official_daily_index"


def parse_matter_identity(title: str):
    match = re.search(r"\b(PL|PLO|PDL|PR)\s*(\d+)\s*/\s*(\d{4})", title or "", re.I)
    if not match:
        return None
    return match.group(1).upper(), match.group(2), match.group(3)


def classify_editorial_priority(candidate: dict) -> dict:
    """Atribui prioridade de acompanhamento previamente revisada; não autoriza envio."""
    identity = candidate.get("matter_identity") or {}
    key = (identity.get("type"), str(identity.get("number")), str(identity.get("year")))
    priorities = {
        ("PLO", "7", "2026"): {
            "level": "high",
            "reason": "Altera a Lei Orgânica quanto à denominação da Guarda Civil Metropolitana para Polícia Municipal.",
        },
        ("PL", "806", "2026"): {
            "level": "high",
            "reason": "Estabelece investigação de vida pregressa como etapa de concursos para carreiras municipais.",
        },
        ("PL", "886", "2026"): {
            "level": "high",
            "reason": "Altera alinhamentos viários da Operação Urbana Consorciada Água Espraiada; acompanhar tramitação, pois a aprovação registrada é apenas em primeira discussão.",
        },
        ("PL", "163", "2026"): {
            "level": "medium_high",
            "reason": "Regula comercialização e consumo de bebidas alcoólicas em estádios e arenas; aprovação registrada apenas em primeira discussão.",
        },
        ("PL", "948", "2025"): {
            "level": "medium",
            "reason": "Altera parâmetros para construção de jiraus no Código de Obras; aprovação registrada apenas em primeira discussão.",
        },
    }
    item = priorities.get(key)
    if not item:
        return {
            "level": "unreviewed",
            "reason": "Sem prioridade editorial previamente revisada; requer avaliação humana.",
            "review_status": "pending_editorial_review",
        }
    stage = candidate.get("approval_stage")
    if stage == "approved_in_first_discussion_not_final":
        bucket = "monitor_until_second_discussion"
    elif stage in {"approved_in_second_discussion", "approved_in_third_discussion"}:
        bucket = "track_post_approval"
    else:
        bucket = "phase_unverified"
    return {
        **item,
        "review_status": "preliminarily_reviewed",
        "tracking_bucket": bucket,
    }


def enrich_vote_candidates(candidates: list[dict], committee_metadata_cache: dict | None = None) -> dict:
    """Enriquece matérias usando primeiro o cadastro de comissões já coletado."""
    committee_metadata_cache = committee_metadata_cache or {}
    cache = {}
    authorship_cache = {}
    external_summary_queries = 0
    external_authorship_queries = 0
    official_mode_cache = {}
    for candidate in candidates:
        identity = parse_matter_identity(candidate.get("title", ""))
        candidate["matter_identity"] = None
        candidate["ementa"] = None
        candidate["promovente"] = None
        candidate["autores"] = []
        candidate["subscritores"] = []
        candidate["matter_summary_status"] = "not_applicable"
        if identity:
            matter_type, number, year = identity
            candidate["matter_identity"] = {
                "type": matter_type, "number": number, "year": year,
                "label": f"{matter_type} {number}/{year}",
            }
            key = (matter_type, number, year)
            if key not in cache:
                cached = committee_metadata_cache.get(key) or {}
                if cached.get("ementa"):
                    cache[key] = {
                        "status": "ok",
                        "ementa": cached.get("ementa"),
                        "promovente": cached.get("promovente"),
                        "source": cached.get("source_url"),
                    }
                else:
                    try:
                        cache[key] = fetch_matter_summary(*key)
                        external_summary_queries += 1
                    except Exception as exc:
                        cache[key] = {"status": "fetch_error", "error": str(exc)}
            details = cache[key]
            candidate["ementa"] = details.get("ementa")
            candidate["promovente"] = details.get("promovente")
            candidate["matter_summary_status"] = details.get("status", "error")
            candidate["matter_summary_source"] = details.get("source")
            if details.get("error"):
                candidate["matter_summary_error"] = details["error"]
            if key not in authorship_cache:
                cached = committee_metadata_cache.get(key) or {}
                if cached.get("authors") or cached.get("subscribers") or cached.get("promovente"):
                    authorship_cache[key] = {
                        "status": "ok",
                        "promovente": [cached["promovente"]] if cached.get("promovente") else [],
                        "authors": cached.get("authors") or [],
                        "subscribers": cached.get("subscribers") or [],
                        "source": cached.get("source_url"),
                    }
                else:
                    try:
                        authorship_cache[key] = fetch_matter_authorship(*key)
                        external_authorship_queries += 1
                    except Exception as exc:
                        authorship_cache[key] = {"status": "fetch_error", "error": str(exc)}
            authorship = authorship_cache[key]
            candidate["promovente"] = candidate.get("promovente") or authorship.get("promovente", [])
            candidate["autores"] = authorship.get("authors", [])
            candidate["subscritores"] = authorship.get("subscribers", [])
            candidate["authorship_status"] = authorship.get("status", "error")
            candidate["authorship_source"] = authorship.get("source")
            if authorship.get("error"):
                candidate["authorship_error"] = authorship["error"]
            record_official_daily_vote_type(candidate)
        title = (candidate.get("title") or "").casefold()
        if any(term in title for term in ("prorrogação da sessão", "adiamento do pl", "adiamento da votação")):
            candidate["editorial_classification"] = "procedural_exclude"
        elif identity and candidate.get("ementa"):
            candidate["editorial_classification"] = "substantive_review"
        else:
            candidate["editorial_classification"] = "pending_identity_or_summary"
        matter_identity = candidate.get("matter_identity") or {}
        official_phase = candidate.get("official_vote_phase")
        phase_stage = {
            "1ª": "approved_in_first_discussion_not_final",
            "2ª": "approved_in_second_discussion",
            "3ª": "approved_in_third_discussion",
        }.get(official_phase)
        candidate["approval_stage"] = phase_stage or "stage_unverified"
        candidate["editorial_priority"] = classify_editorial_priority(candidate)
        candidate["message_preview"] = {
            "heading": matter_identity.get("label") or candidate.get("title"),
            "ementa": candidate.get("ementa"),
            "date": candidate.get("date"),
            "index_date": candidate.get("index_date"),
            "result": candidate.get("result"),
            "vote_type": candidate.get("vote_type"),
            "official_vote_phase": official_phase,
            "approval_stage": candidate["approval_stage"],
            "summary": candidate.get("summary"),
            "source_url": candidate.get("source_url"),
        }
    return {
        "queried_matters": len(cache),
        "external_summary_queries": external_summary_queries,
        "external_authorship_queries": external_authorship_queries,
        "vote_type_source": "índice diário oficial; não cruza com o histórico completo de outras fases da matéria",
        "summary_ok": sum(1 for x in cache.values() if x.get("status") == "ok"),
        "summary_failed_or_missing": sum(1 for x in cache.values() if x.get("status") != "ok"),
        "note": "Metadados de ementa e autoria obtidos prioritariamente de ProjetosReunioesDeComissao, com ProjetoResumoJSON e ProjetosAutoresJSON como fallback. Tipo de voto segue o índice diário oficial. Classificação editorial é preliminar; procedimentos são excluídos da prévia substantiva.",
    }


def update_tracking_state(candidates: list[dict], collected_at: str) -> dict:
    """Persiste o acompanhamento por matéria e detecta avanço de 1ª para 2ª/3ª discussão."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if TRACKING_STATE_PATH.exists():
        try:
            state = json.loads(TRACKING_STATE_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            state = {"version": 1, "matters": {}}
    else:
        state = {"version": 1, "matters": {}}
    if not isinstance(state, dict) or not isinstance(state.get("matters"), dict):
        state = {"version": 1, "matters": {}}

    matters = state["matters"]
    transitions = []
    stage_rank = {
        "approved_in_first_discussion_not_final": 1,
        "approved_in_second_discussion": 2,
        "approved_in_third_discussion": 3,
    }
    for candidate in candidates:
        identity = candidate.get("matter_identity") or {}
        priority = candidate.get("editorial_priority") or {}
        if candidate.get("alert_status") != "eligible_for_review" or priority.get("level") in (None, "unreviewed"):
            continue
        if not all(identity.get(field) for field in ("type", "number", "year")):
            continue

        key = f'{identity["type"]} {identity["number"]}/{identity["year"]}'
        stage = candidate.get("approval_stage", "stage_unverified")
        rank = stage_rank.get(stage, 0)
        previous = matters.get(key, {})
        previous_rank = int(previous.get("stage_rank", 0) or 0)
        current = dict(previous)
        current.update({
            "matter": key,
            "priority": priority.get("level"),
            "priority_reason": priority.get("reason"),
            "last_seen_at": collected_at,
            "last_observed_vote_date": candidate.get("date"),
            "last_observed_app_id": candidate.get("app_id"),
            "last_observed_result": candidate.get("result"),
            "last_observed_stage": stage,
            # O estágio consolidado nunca regride por uma leitura posterior incompleta.
            "last_stage": stage if rank >= previous_rank else previous.get("last_stage", stage),
            "stage_rank": max(previous_rank, rank),
        })
        if rank >= previous_rank:
            current["last_vote_date"] = candidate.get("date")
            current["last_app_id"] = candidate.get("app_id")
            current["last_result"] = candidate.get("result")

        if rank == 1 and previous_rank < 1:
            current["tracking_status"] = "awaiting_second_discussion"
            current["first_discussion_date"] = candidate.get("date")
        elif rank == 2 and previous_rank < 2:
            current["tracking_status"] = "second_discussion_approved"
            current["second_discussion_date"] = candidate.get("date")
        elif rank >= 3 and previous_rank < 3:
            current["tracking_status"] = "third_discussion_approved"
            current["third_discussion_date"] = candidate.get("date")
        elif rank == 0 and not current.get("tracking_status"):
            current["tracking_status"] = "phase_unverified"

        # Registra qualquer avanço validado, inclusive de 2ª para 3ª discussão.
        if rank > previous_rank and previous_rank > 0:
            previous_stage = {
                1: "approved_in_first_discussion_not_final",
                2: "approved_in_second_discussion",
            }.get(previous_rank, "stage_unverified")
            event_name = {
                2: "second_discussion_approved",
                3: "third_discussion_approved",
            }.get(rank, "discussion_stage_advanced")
            transitions.append({
                "matter": key,
                "event": event_name,
                "priority": priority.get("level"),
                "previous_stage": previous_stage,
                "current_stage": stage,
                "date": candidate.get("date"),
                "result": candidate.get("result"),
                "source_url": candidate.get("source_url"),
                "alert_status": "eligible_for_review",
            })

        if previous_rank >= 2 and rank < previous_rank:
            current["tracking_status"] = previous.get("tracking_status")
        matters[key] = current

        candidate["tracking_status"] = current.get("tracking_status")
        candidate["tracking_transition"] = next(
            (event["event"] for event in transitions if event["matter"] == key),
            None,
        )
        candidate.setdefault("message_preview", {})
        candidate["message_preview"]["editorial_priority"] = priority.get("level")
        candidate["message_preview"]["tracking_status"] = current.get("tracking_status")
        candidate["message_preview"]["tracking_transition"] = candidate["tracking_transition"]

    state["version"] = 1
    state["updated_at"] = collected_at
    state["matters"] = matters
    # Grava em arquivo temporário no mesmo diretório e substitui atomicamente
    # para evitar deixar o JSON truncado se o processo for interrompido durante a escrita.
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=STATE_DIR,
        prefix=f".{TRACKING_STATE_PATH.name}.",
        suffix=".tmp",
        delete=False,
    ) as temporary_file:
        temporary_file.write(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
        temporary_path = Path(temporary_file.name)
    os.replace(temporary_path, TRACKING_STATE_PATH)
    counts = {}
    for item in matters.values():
        status = item.get("tracking_status", "unknown")
        counts[status] = counts.get(status, 0) + 1
    return {
        "tracked_matters": len(matters),
        "status_counts": counts,
        "transitions_detected": transitions,
        "state_file": "data/camara/state/tracked_matters.json",
        "note": "Estado persistente por matéria; transições são registradas apenas quando a fase oficial validada avança.",
    }


def main() -> int:
    today = datetime.now(TZ).date()
    cutoff = today - timedelta(days=2)
    session_cutoff = today - timedelta(days=30)
    year = os.getenv("CAMARA_TARGET_YEAR", "").strip() or str(today.year)
    RAW.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    report = {
        "collected_at": datetime.now(TZ).isoformat(),
        "year": year,
        "window_start": cutoff.isoformat(),
        "sources": {},
        "recent_sessions": [],
        "committee_project_count": 0,
        "committee_samples": [],
        "committee_activity_records": [],
        "schema_samples": {},
        "status": "ok",
        "telegram_sent": False,
        "note": "Coleta exploratória; nenhum alerta enviado antes da validação dos campos e datas.",
    }

    try:
        payload = fetch_xml("PautasSessoesPlenarias", {"Ano": year})
        (RAW / f"pautas_sessoes_{year}.xml").write_bytes(payload)
        sessions = parse_sessions(payload, session_cutoff, today)
        for session in sessions:
            if session.get("key"):
                try:
                    session["extended_agenda"] = fetch_extended_session_agenda(session["key"])
                except Exception as agenda_exc:
                    session["extended_agenda"] = {"status": "error", "error": str(agenda_exc)}
        report["recent_sessions"] = sessions
        report["session_window_start"] = session_cutoff.isoformat()
        report["sources"]["pautas_sessoes_plenarias"] = {
            "status": "ok", "bytes": len(payload), "recent_sessions": len(sessions)
        }
        print(f"[OK] PautasSessoesPlenarias: {len(sessions)} sessões na janela")
    except Exception as exc:
        report["sources"]["pautas_sessoes_plenarias"] = {"status": "error", "error": str(exc)}
        report["status"] = "partial"
        print(f"[ERRO] PautasSessoesPlenarias: {exc}")

    for kind in ("PL", "PLO", "PDL", "PR"):
        name = f"ProjetosReunioesDeComissao_{kind}"
        try:
            payload = fetch_xml("ProjetosReunioesDeComissao", {"ano": year, "tipo": kind})
            (RAW / f"reunioes_comissao_{year}_{kind}.xml").write_bytes(payload)
            summary = summarize_projects(payload)
            committee_source_url = (
                f"{BASE}/ProjetosReunioesDeComissao?"
                f"{urllib.parse.urlencode({'ano': year, 'tipo': kind})}"
            )
            activity = extract_committee_activity(payload, committee_source_url)
            report["committee_activity_records"].extend(activity)
            report["committee_project_count"] += summary["project_count"]
            report["committee_samples"].extend(summary["samples"])
            if kind == "PL":
                report["schema_samples"][name] = summary["schema"]
                print("[SCHEMA] " + json.dumps(summary["schema"], ensure_ascii=False)[:12000])
            report["sources"][name] = {
                "status": "ok", "bytes": len(payload),
                "projects": summary["project_count"],
            }
            print(f"[OK] {name}: {summary['project_count']} projetos")
        except Exception as exc:
            report["sources"][name] = {"status": "error", "error": str(exc)}
            report["status"] = "partial"
            print(f"[ERRO] {name}: {exc}")

    # Auditoria direcionada: consulta cada ano de apresentação dos projetos
    # pendentes e preserva a estrutura completa dos registros XML.
    target_projects = {
        ("PL", "595", "2023"),
        ("PL", "940", "2025"),
        ("PL", "1125", "2025"),
        ("PL", "1235", "2025"),
        ("PL", "1393", "2025"),
        ("PL", "1481", "2025"),
        ("PL", "225", "2026"),
        ("PL", "248", "2026"),
    }
    report["committee_target_audit"] = []
    for target_year in ("2023", "2025", "2026"):
        try:
            payload = fetch_xml("ProjetosReunioesDeComissao", {
                "ano": target_year, "tipo": "PL"
            })
            root = ET.fromstring(payload)
            found = 0
            for node in root.iter():
                if local_name(node.tag).lower() != "projeto":
                    continue
                identity = (
                    child_text(node, "Tipo"),
                    child_text(node, "Numero"),
                    child_text(node, "Ano"),
                )
                if identity not in target_projects:
                    continue
                found += 1
                record = {
                    "type": identity[0],
                    "number": identity[1],
                    "year": identity[2],
                    "key": child_text(node, "Chave"),
                    "xml_data": xml_to_data(node),
                    "committee_report_metadata": extract_committee_report_metadata(node),
                    "xml_sample": ET.tostring(node, encoding="unicode")[:16000],
                }
                report["committee_target_audit"].append(record)
            label = f"auditoria_comissoes_PL_{target_year}"
            report["sources"][label] = {
                "status": "ok", "bytes": len(payload),
                "target_projects_found": found,
            }
            print(f"[AUDITORIA] PLs-alvo em {target_year}: {found}")
        except Exception as exc:
            label = f"auditoria_comissoes_PL_{target_year}"
            report["sources"][label] = {"status": "error", "error": str(exc)}
            report["status"] = "partial"
            print(f"[ERRO] {label}: {exc}")

    report["committee_metadata_audit"] = audit_committee_metadata(
        report["committee_target_audit"]
    )

    # Consulta direcionada do serviço de comissões designadas, que aceita número
    # específico de matéria. Objetivo: comparar os dados resumidos com a trilha
    # de encaminhamentos sem presumir que designação equivale a deliberação.
    report["targeted_commission_designations"] = []
    for target_type, target_number, target_year in sorted(target_projects):
        try:
            payload = fetch_xml("ProjetosComissoesDesignadas", {
                "ano": target_year, "tipo": target_type, "numero": target_number
            })
            (RAW / f"comissoes_designadas_{target_type}_{target_number}_{target_year}.xml").write_bytes(payload)
            root = ET.fromstring(payload)
            projects = [node for node in root.iter() if local_name(node.tag).lower() == "projeto"]
            report["targeted_commission_designations"].append({
                "matter": f"{target_type} {target_number}/{target_year}",
                "status": "ok",
                "project_count": len(projects),
                "xml_sample": ET.tostring(projects[0], encoding="unicode")[:20000] if projects else ET.tostring(root, encoding="unicode")[:20000],
            })
            print(f"[AUDITORIA DIRECIONADA] {target_type} {target_number}/{target_year}: {len(projects)} projeto(s)")
        except Exception as exc:
            report["targeted_commission_designations"].append({
                "matter": f"{target_type} {target_number}/{target_year}",
                "status": "error",
                "error": str(exc),
            })
            report["status"] = "partial"
            print(f"[ERRO] consulta direcionada {target_type} {target_number}/{target_year}: {exc}")

    # Diagnóstico das operações JSON de deliberações plenárias e eventos.
    # A documentação distingue essas operações JSON das operações XML; por isso
    # a resposta é inspecionada sem forçar ET.fromstring.
    for method, params, label in (
        ("FasesDeDeliberacaoJSON", {"ano": year}, f"fases_deliberacao_{year}"),
    ):
        try:
            payload = fetch_payload(method, params)
            (RAW / f"{label}.json").write_bytes(payload)
            details = inspect_structured_payload(payload)
            audit = audit_deliberations(payload)
            report["deliberation_audit"] = audit
            report["sources"][label] = {
                "status": "ok", "bytes": len(payload),
                "format": details["format"], "top_level_type": details["top_level_type"],
                "item_count": details["item_count"],
            }
            print(f"[OK] {method}: {audit['projects_with_results']} matérias com resultados; {audit['result_count']} resultados")
        except Exception as exc:
            report["sources"][label] = {"status": "error", "error": str(exc)}
            report["status"] = "partial"
            print(f"[ERRO] {method}: {exc}")

    for offset in range(3):
        event_date = today - timedelta(days=offset)
        date_text = event_date.isoformat()
        label = f"eventos_{date_text}"
        try:
            payload = fetch_payload("MateriasEventosJSON", {"dataPesquisa": date_text})
            (RAW / f"{label}.json").write_bytes(payload)
            details = inspect_structured_payload(payload)
            audit = audit_events(payload)
            report.setdefault("event_audits", {})[date_text] = audit
            report["sources"][label] = {
                "status": "ok", "bytes": len(payload),
                "format": details["format"], "top_level_type": details["top_level_type"],
                "item_count": details["item_count"],
            }
            print(f"[OK] MateriasEventosJSON {date_text}: {audit['matters']} matérias; {audit['classified_events']} eventos candidatos")
        except Exception as exc:
            report["sources"][label] = {"status": "error", "error": str(exc)}
            report["status"] = "partial"
            print(f"[ERRO] MateriasEventosJSON {date_text}: {exc}")

    # Integra a auditoria da fonte oficial de votações executada imediatamente
    # antes deste coletor no workflow. Não transforma registros simbólicos em
    # votações nominais nem presume resultado quando o detalhe não o informa.
    vote_audit_path = RAW / "votacoes_nominais_audit.json"
    if vote_audit_path.exists():
        try:
            vote_audit = json.loads(vote_audit_path.read_text(encoding="utf-8"))
            vote_records = vote_audit.get("records", [])
            nominal = [r for r in vote_records if str(r.get("app_id", "")).startswith("Nominal-")]
            symbolic = [r for r in vote_records if str(r.get("app_id", "")).startswith("Simbolica-")]
            report["voting_audit"] = {
                "source": vote_audit.get("source"),
                "daily_status": vote_audit.get("daily_status", []),
                "records_found": len(vote_records),
                "details_ok": vote_audit.get("details_ok", 0),
                "details_failed": vote_audit.get("details_failed", 0),
                "nominal_count": len(nominal),
                "nominal_consistency_counts": {
                    status: sum(1 for r in nominal if r.get("consistency_status") == status)
                    for status in ("match", "mismatch", "insufficient_data")
                },
                "symbolic_count": len(symbolic),
                "symbolic_results": {
                    result: sum(1 for r in symbolic if r.get("result") == result)
                    for result in sorted({r.get("result") for r in symbolic if r.get("result")})
                },
                "records": [
                    {
                        "app_id": r.get("app_id"),
                        "date": r.get("date"),
                        "index_date": r.get("index_date"),
                        "url": r.get("url"),
                        "title": r.get("title"),
                        "result": r.get("result"),
                        "vote_type": "nominal" if r in nominal else "symbolic",
                        "summary": r.get("summary"),
                        "summary_total": r.get("summary_total"),
                        "vote_count": r.get("vote_count"),
                        "vote_counts_from_detail": r.get("vote_counts_from_detail"),
                        "consistency_status": r.get("consistency_status"),
                        "votes": r.get("votes", []) if r in nominal else [],
                    }
                    for r in vote_records
                ],
                "validation_note": (
                    "A correspondência nominal valida apenas a igualdade entre o placar "
                    "resumido e a lista individual capturada. Votações simbólicas não "
                    "possuem lista nominal; data de índice não deve ser confundida com "
                    "data de decisão sem confirmação adicional."
                ),
            }
        except Exception as exc:
            report["voting_audit"] = {"status": "error", "error": str(exc)}
            report["status"] = "partial"
    else:
        report["voting_audit"] = {
            "status": "missing",
            "note": "Arquivo da auditoria de votações não foi produzido antes do coletor.",
        }
        report["status"] = "partial"

    # Prepara candidatos de alerta a partir das votações oficiais já auditadas.
    # A lista é apenas interna: nenhuma mensagem é enviada ao Telegram nesta etapa.
    voting_audit = report.get("voting_audit", {})
    vote_records = voting_audit.get("records", [])
    candidates = []
    for record in vote_records:
        result_text = str(record.get("result") or "").strip()
        normalized_result = result_text.casefold()
        if not result_text or not any(term in normalized_result for term in ("aprovado", "rejeitado")):
            continue
        candidate = {
            "app_id": record.get("app_id"),
            "date": record.get("date"),
            "index_date": record.get("index_date"),
            "source_url": record.get("source_url") or record.get("url"),
            "title": record.get("title"),
            "result": result_text,
            "vote_type": record.get("vote_type"),
            "summary": record.get("summary", {}),
            "summary_total": record.get("summary_total"),
            "consistency_status": record.get("consistency_status"),
            "votes": record.get("votes", []),
            "alert_status": "eligible_for_review" if (
                record.get("vote_type") == "nominal" and record.get("consistency_status") == "match"
            ) else "hold_for_validation",
        }
        candidates.append(candidate)
    committee_metadata_cache = {}
    for project in report.get("committee_activity_records", []):
        key = (
            str(project.get("type") or "").upper(),
            str(project.get("number") or ""),
            str(project.get("year") or ""),
        )
        committee_metadata_cache[key] = project
    report["vote_enrichment_audit"] = enrich_vote_candidates(candidates, committee_metadata_cache)
    for candidate in candidates:
        classification = candidate.get("editorial_classification")
        if classification == "procedural_exclude":
            candidate["alert_status"] = "excluded_procedural"
        elif (
            classification == "substantive_review"
            and candidate.get("vote_type") == "nominal"
            and candidate.get("consistency_status") == "match"
            and candidate.get("vote_type_validation_status") in {"match", "official_daily_index"}
        ):
            candidate["alert_status"] = "eligible_for_review"
        else:
            candidate["alert_status"] = "hold_for_validation"

    report["matter_tracking"] = update_tracking_state(
        candidates, report["collected_at"]
    )

    report["vote_alert_candidates"] = {
        "total": len(candidates),
        "eligible_for_review": sum(1 for x in candidates if x["alert_status"] == "eligible_for_review"),
        "hold_for_validation": sum(1 for x in candidates if x["alert_status"] == "hold_for_validation"),
        "excluded_procedural": sum(1 for x in candidates if x["alert_status"] == "excluded_procedural"),
        "records": candidates,
        "editorial_priority_summary": {
            "high": sum(1 for x in candidates if x.get("alert_status") == "eligible_for_review" and x.get("editorial_priority", {}).get("level") == "high"),
            "medium_high": sum(1 for x in candidates if x.get("alert_status") == "eligible_for_review" and x.get("editorial_priority", {}).get("level") == "medium_high"),
            "medium": sum(1 for x in candidates if x.get("alert_status") == "eligible_for_review" and x.get("editorial_priority", {}).get("level") == "medium"),
            "unreviewed": sum(1 for x in candidates if x.get("alert_status") == "eligible_for_review" and x.get("editorial_priority", {}).get("level") == "unreviewed"),
            "tracking_buckets": {
                bucket: sum(1 for x in candidates if x.get("alert_status") == "eligible_for_review" and x.get("editorial_priority", {}).get("tracking_bucket") == bucket)
                for bucket in ("monitor_until_second_discussion", "track_post_approval", "phase_unverified")
            },
            "note": "Prioridade editorial preliminar baseada em revisão humana pontual; não é juízo definitivo de mérito nem autorização de envio.",
        },
        "telegram_sent": False,
        "note": (
            "Somente votações nominais com placar consistente, matéria identificada e ementa "
            "substantiva ficam elegíveis para revisão. O tipo nominal/simbólico é lido do índice diário oficial; "
            "não há cruzamento automático com o histórico de outras fases da matéria. "
            "A classificação nominal/simbólica segue o índice diário oficial; fases distintas da matéria "
            "não são cruzadas automaticamente. Procedimentos são excluídos. "
            "Elegibilidade técnica não representa aprovação editorial final nem autorização para envio."
        ),
    }

    report_path = REPORTS / "latest.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    dated = REPORTS / f"{datetime.now(TZ):%Y%m%dT%H%M%S}.json"
    dated.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[RELATORIO] {report_path}")
    print(f"[RESUMO] status={report['status']}; sessões recentes={len(report['recent_sessions'])}; projetos com dados de comissão={report['committee_project_count']}")
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
