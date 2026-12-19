#!/usr/bin/env python3
"""Diagnóstico somente de leitura das páginas oficiais de sessões e votações plenárias da ALESP."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

BASE = "https://www.al.sp.gov.br"
SESSION_INDEX = BASE + "/sessao-plenaria/pesquisa/"
VOTING_PAGE = BASE + "/sessao-plenaria/?tab=votacoes"
LEGACY_VOTING_PAGE = BASE + "/alesp/votacoes-no-plenario/?anoSessao=" + str(datetime.now().year)
HEADERS = {"User-Agent": "Monitor-ALESP/0.1 (public-interest open-data monitor)"}
TIMEOUT = 45


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = False
        self.title_text = []
        self.anchors = []
        self.scripts = []
        self._anchor = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.title = True
        elif tag == "a":
            self._anchor = {"href": attrs.get("href", ""), "text": ""}
        elif tag == "script" and attrs.get("src"):
            self.scripts.append(attrs["src"])

    def handle_endtag(self, tag):
        if tag == "title":
            self.title = False
        elif tag == "a" and self._anchor is not None:
            self.anchors.append(self._anchor)
            self._anchor = None

    def handle_data(self, data):
        if self.title:
            self.title_text.append(data.strip())
        if self._anchor is not None:
            self._anchor["text"] += " " + data.strip()


def parse_page(html: str, base_url: str) -> dict:
    parser = PageParser()
    parser.feed(html)
    links = []
    for item in parser.anchors:
        href = item["href"].strip()
        if href:
            links.append({"text": " ".join(item["text"].split())[:240],
                          "url": urljoin(base_url, href)})
    return {"title": " ".join(x for x in parser.title_text if x),
            "links": links,
            "scripts": [urljoin(base_url, src) for src in parser.scripts]}


def extract_bundle_routes(source: str) -> list[str]:
    """Localiza caminhos/URLs relevantes no bundle SPA sem executar JavaScript."""
    patterns = [
        r"""["'`]([^"'`]{0,180}(?:api|sess[aã]o|vota(?:c(?:ao|oes)|ç(?:ão|ões))|vota[cç][aã]o(?:s)?|plen[aá]rio|pesquisa)[^"'`]{0,180})["'`]""",
        r"""https?://[^"'\s<>]+""",
    ]
    found = []
    for pattern in patterns:
        for match in re.finditer(pattern, source, re.I):
            value = match.group(1) if match.lastindex else match.group(0)
            value = value.strip()
            if value and value not in found:
                found.append(value[:300])
    return found[:250]


def fetch_page(url: str) -> dict:
    request = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read()
            final_url = response.geturl()
            status = response.status
            content_type = response.headers.get("Content-Type", "")
        html = body.decode("utf-8", errors="replace")
        parsed = parse_page(html, final_url)
        return {
            "requested_url": url, "final_url": final_url, "http_status": status,
            "content_type": content_type, "bytes": len(body), "title": parsed["title"],
            "links": parsed["links"][:250], "scripts": parsed["scripts"][:100],
            "session_links": [link for link in parsed["links"]
                              if re.search(r"/sessao-plenaria/\d+/", link["url"])],
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"requested_url": url, "status": "error",
                "error": f"{type(exc).__name__}: {exc}"}


def inspect_bundle(url: str) -> dict:
    try:
        request = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            source = response.read().decode("utf-8", errors="replace")
            paths = sorted(set(re.findall(
                r"""(?:\./)?(?:legis-web-files/)?[A-Za-z0-9_-]+-[A-Za-z0-9_-]+\.js""",
                source)))
            api_hosts = sorted(set(re.findall(
                r"""https://[A-Za-z0-9.-]*al\.sp\.gov\.br""", source)))
            contexts = []
            for host in api_hosts:
                for match in list(re.finditer(re.escape(host), source))[:8]:
                    contexts.append(source[max(0, match.start()-350):min(len(source), match.end()+1200)])
            source_excerpt = source if any(
                marker in url.lower()
                for marker in ("sessao-plenaria-api", "votacao-deputados",
                               "processo-view", "proposicao-view", "ementas-com-links")
            ) else None
            endpoint_contexts = []
            for marker in ("sessoes-plenarias", "/votacao/", "votacoes", "propositura", "proposicao", "documento", "processo", "/detalhes/"):
                for match in list(re.finditer(re.escape(marker), source, re.I))[:40]:
                    endpoint_contexts.append(source[max(0, match.start()-500):min(len(source), match.end()+900)])
            return {"url": response.geturl(), "http_status": response.status,
                    "bytes": len(source), "relevant_strings": extract_bundle_routes(source),
                    "referenced_js": paths[:100], "api_hosts": api_hosts,
                    "api_contexts": contexts, "endpoint_contexts": endpoint_contexts,
                    "source_excerpt": source_excerpt}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"url": url, "status": "error",
                "error": f"{type(exc).__name__}: {exc}"}


def fetch_json_probe(url: str) -> dict:
    """Consulta endpoint público da API sem alterar estado."""
    request = urllib.request.Request(url, headers={
        **HEADERS, "Accept": "application/json",
        "Referer": BASE + "/sessao-plenaria/",
    })
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read()
            content_type = response.headers.get("Content-Type", "")
            raw = body.decode("utf-8", errors="replace")
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = None
            return {
                "url": url, "http_status": response.status,
                "content_type": content_type, "bytes": len(body),
                "payload": payload if payload is not None else raw[:4000],
            }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"url": url, "status": "error",
                "error": f"{type(exc).__name__}: {exc}"}


def collect_session_records(value):
    """Localiza listas de registros em respostas paginadas."""
    if isinstance(value, list):
        if value and all(isinstance(item, dict) for item in value):
            return value
        for item in value:
            found = collect_session_records(item)
            if found:
                return found
    elif isinstance(value, dict):
        for key in ("content", "items", "resultados", "dados", "data", "records"):
            if key in value:
                found = collect_session_records(value[key])
                if found:
                    return found
    return []


def parse_voting_report_text(text: str) -> dict:
    """Extrai metadados e placar do quadro-resumo do relatório oficial."""
    normalized = text.replace("\r", "\n").replace("\xa0", " ")
    lines = [re.sub(r"\s+", " ", line).strip() for line in normalized.splitlines()]
    lines = [line for line in lines if line]
    title = ""
    for i, line in enumerate(lines):
        if "Relatório de Verificação de Votação" in line and i + 1 < len(lines):
            title = lines[i + 1]
            break
    session = session_date = session_time = None
    for line in lines:
        match = re.search(r"(\d+)\s*[ªº]?\s+Sessão\s+(.+?)\s+de\s+(\d{2}/\d{2}/\d{4})(?:\s+às\s+(\d{2}:\d{2}:\d{2}))?", line, re.I)
        if match:
            session = f"{match.group(1)}ª Sessão {match.group(2)}"
            session_date = match.group(3)
            session_time = match.group(4)
            break
    summary = normalized[normalized.find("Votos Sim"):] if "Votos Sim" in normalized else ""
    summary = summary.split("Total", 1)[0]
    def summary_count(label):
        match = re.search(r"(?m)^\s*" + re.escape(label) + r"\s+(\d+)\b", summary, re.I)
        return int(match.group(1)) if match else None
    counts = {
        "votes_yes": summary_count("Votos Sim"),
        "votes_no": summary_count("Votos Não"),
        "abstentions": summary_count("Abstenção"),
        "blank_votes": summary_count("Em Branco"),
        "president_votes": summary_count("Presidente"),
    }
    total_match = re.search(r"\bTotal\s+(\d+)\b", normalized, re.I)
    result = None
    if re.search(r"\bAprovado\b", normalized, re.I):
        result = "Aprovado"
    elif re.search(r"\bRejeitado\b", normalized, re.I):
        result = "Rejeitado"
    return {
        "title": title, "session": session, "session_date": session_date,
        "session_time": session_time, **counts,
        "total_votes": int(total_match.group(1)) if total_match else None,
        "result": result,
    }



VOTING_PARTIES = (
    "FED PT/PC DO B/PV", "FED UNIÃO/PROGR", "FED PSDB/CID",
    "FED PSOL/REDE", "FED PRD/SOLID", "REPUBLICANOS",
    "PODEMOS", "MISSÃO", "MDB", "NOVO", "PSB", "PSD", "PL",
)
VOTING_PARTY_RE = re.compile(
    "(" + "|".join(re.escape(item) for item in sorted(VOTING_PARTIES, key=len, reverse=True)) + ")",
    re.I,
)
VOTING_STATUS_RE = re.compile(r"(Obstrução|Licenciado|Sim|Não|---)\s*$", re.I)


def parse_voting_side(text: str) -> dict | None:
    """Interpreta uma das duas colunas de parlamentares do PDF."""
    text = text.strip()
    if not text:
        return None
    party_match = VOTING_PARTY_RE.search(text)
    if not party_match:
        return None
    status_match = VOTING_STATUS_RE.search(text[party_match.end():])
    if not status_match:
        return None
    prefix = text[:party_match.start()].strip()
    marker = None
    marker_match = re.match(r"^([LPG])\s+", prefix, re.I)
    if marker_match:
        marker = marker_match.group(1).upper()
        prefix = prefix[marker_match.end():].strip()
    name = re.sub(r"\s+", " ", prefix).strip()
    if not name:
        return None
    return {
        "name": name,
        "marker": marker,
        "party": party_match.group(1),
        "vote": status_match.group(1),
    }


def parse_individual_voting_records(text: str) -> list[dict]:
    """Extrai os parlamentares das duas colunas sem misturar partido e voto."""
    records = []
    in_table = False
    for line in text.splitlines():
        if "Parlamentar" in line and "Partido" in line and "Voto" in line:
            in_table = True
            continue
        if in_table and re.search(r"^\s*Votos Sim\b", line):
            break
        if not in_table:
            continue
        # Os PDFs oficiais usam duas colunas alinhadas; a segunda começa
        # aproximadamente na posição 64 do texto extraído em modo layout.
        for cell in (line[:64], line[64:]):
            record = parse_voting_side(cell)
            if record:
                records.append(record)
    return records


def validate_individual_voting_records(records: list[dict], scoreboard: dict) -> dict:
    """Compara os votos nominais extraídos com o quadro-resumo oficial."""
    counts = {
        "votes_yes": sum(item["vote"] == "Sim" for item in records),
        "votes_no": sum(item["vote"] == "Não" for item in records),
        "abstentions": sum(item["vote"] == "Abstenção" for item in records),
        "obstruction": sum(item["vote"] == "Obstrução" for item in records),
        "licensed": sum(item["vote"] == "Licenciado" for item in records),
        "no_record": sum(item["vote"] == "---" for item in records),
    }
    checks = {
        key: counts[key] == scoreboard.get(key)
        for key in ("votes_yes", "votes_no", "abstentions")
        if scoreboard.get(key) is not None
    }
    return {
        "individual_count": len(records),
        "counts": counts,
        "scoreboard_checks": checks,
        "scoreboard_consistent": bool(checks) and all(checks.values()),
    }


def fetch_pdf_probe(url: str, index: int) -> dict:
    """Baixa amostra de documento oficial de votação para inspeção posterior."""
    request = urllib.request.Request(url, headers={
        **HEADERS, "Accept": "application/pdf,application/octet-stream,*/*",
        "Referer": BASE + "/sessao-plenaria/?tab=votacoes",
    })
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read()
            content_type = response.headers.get("Content-Type", "")
            status = response.status
            final_url = response.geturl()
        is_pdf = body.startswith(b"%PDF-")
        relative = "data/reports/plenario_pdfs/voting_document_%02d.pdf" % index
        if is_pdf:
            path = Path(relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        parsed_report = None
        if is_pdf:
            try:
                import io
                from pypdf import PdfReader
                pdf_text = "\n".join(page.extract_text(extraction_mode="layout") or "" for page in PdfReader(io.BytesIO(body)).pages)
                parsed_report = parse_voting_report_text(pdf_text)
                individual_records = parse_individual_voting_records(pdf_text)
                parsed_report["individual_voting"] = validate_individual_voting_records(
                    individual_records, parsed_report
                )
                parsed_report["individual_records"] = individual_records
            except Exception as exc:
                parsed_report = {"parse_error": f"{type(exc).__name__}: {exc}"}
        return {"url": url, "final_url": final_url, "http_status": status,
                "content_type": content_type, "bytes": len(body),
                "pdf_signature_valid": is_pdf, "artifact_path": relative if is_pdf else None,
                "parsed_report": parsed_report}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"url": url, "status": "error", "error": str(exc)}



def build_normalized_voting_records(session_details: list[dict],
                                    voting_documents: list[dict]) -> list[dict]:
    """Relaciona cada relatório de votação aos metadados oficiais da sessão."""
    sessions = {}
    for item in session_details:
        detail = item.get("payload") or {}
        session_id = detail.get("id")
        if session_id is not None:
            session_type = detail.get("tipo") or {}
            session_status = detail.get("situacao") or {}
            sessions[session_id] = {
                "session_id": session_id,
                "session_title": detail.get("titulo"),
                "session_number": detail.get("numero"),
                "session_type": session_type.get("nome") if isinstance(session_type, dict) else session_type,
                "session_start": detail.get("dtInicio"),
                "session_end": detail.get("dtFim"),
                "session_status": session_status.get("nome") if isinstance(session_status, dict) else session_status,
                "legislature": (detail.get("legislatura") or {}).get("nuLegislatura"),
                "session_summary": detail.get("ementa"),
            }
    normalized = []
    for document in voting_documents:
        parsed = document.get("parsed_report") or {}
        session = sessions.get(document.get("session_id"), {})
        description = document.get("vote_description") or parsed.get("title")
        category = (
            "procedural_request"
            if re.match(r"^\s*(?:REQ\.?\s+|REQUERIMENTO\b)", description or "", re.I)
            else "substantive_or_amendment_vote"
        )
        normalized.append({
            **session,
            "proposal_id": document.get("proposal_id"),
            "proposal_type": document.get("proposal_type"),
            "proposal_number": document.get("proposal_number"),
            "proposal_year": document.get("proposal_year"),
            "proposal_ementa": document.get("proposal_ementa"),
            "vote_description": description,
            "vote_category": category,
            "document_url": document.get("url"),
            "scoreboard": {
                key: parsed.get(key) for key in (
                    "votes_yes", "votes_no", "abstentions", "blank_votes",
                    "president_votes", "total_votes", "result",
                )
            },
            "individual_voting": parsed.get("individual_voting"),
            "individual_records": parsed.get("individual_records", []),
        })
    return normalized


def fetch_recent_session_pages(host: str, start_date: str, end_date: str,
                               page_size: int = 100, max_pages: int = 20) -> dict:
    """Consulta todas as páginas disponíveis no intervalo, com limite de segurança."""
    from urllib.parse import urlencode
    pages = []
    records_by_id = {}
    total_pages = None
    for page_number in range(max_pages):
        query = urlencode({
            "page": page_number, "size": page_size,
            "dataInicial": start_date, "dataFinal": end_date,
        })
        response = fetch_json_probe(host + "/sessoes-plenarias/consulta?" + query)
        pages.append(response)
        payload = response.get("payload") or {}
        page_records = collect_session_records(payload)
        for item in page_records:
            key = item.get("id")
            records_by_id[key if key is not None else json.dumps(item, sort_keys=True)] = item
        if not isinstance(payload, dict):
            break
        total_pages = payload.get("totalPages", total_pages)
        if payload.get("last") is True:
            break
        if total_pages is not None and page_number + 1 >= int(total_pages):
            break
        if not page_records:
            break
    return {
        "start_date": start_date, "end_date": end_date,
        "page_size": page_size, "max_pages": max_pages,
        "pages_requested": len(pages), "total_pages_reported": total_pages,
        "page_limit_reached": len(pages) == max_pages and
                              (total_pages is None or len(pages) < int(total_pages)),
        "records": list(records_by_id.values()), "pages": pages,
    }


def summarize_session_vote_coverage(session_details: list[dict],
                                    session_votes: list[dict],
                                    voting_documents: list[dict]) -> dict:
    """Resume cobertura por sessão sem inferir que sessão sem PDF não teve votação."""
    docs_by_session = {}
    for document in voting_documents:
        docs_by_session.setdefault(document.get("session_id"), []).append(document)
    rows = []
    for index, detail_response in enumerate(session_details):
        detail = detail_response.get("payload") or {}
        session_id = detail.get("id")
        votes_response = session_votes[index] if index < len(session_votes) else {}
        vote_payload = votes_response.get("payload")
        vote_records = collect_session_records(vote_payload)
        documents = docs_by_session.get(session_id, [])
        rows.append({
            "session_id": session_id,
            "session_title": detail.get("titulo"),
            "session_start": detail.get("dtInicio"),
            "session_status": detail.get("situacao"),
            "published_nominal_vote_records": len(vote_records),
            "pdfs_downloaded": len(documents),
            "pdf_parse_errors": sum(
                bool((item.get("parsed_report") or {}).get("parse_error"))
                for item in documents
            ),
            "individual_scoreboards_consistent": sum(
                bool(((item.get("parsed_report") or {}).get("individual_voting") or {}).get("scoreboard_consistent"))
                for item in documents
            ),
            "coverage_note": (
                "records_returned_by_official_votacoes_endpoint"
                if vote_records else
                "no_nominal_vote_record_returned_by_endpoint; does_not_prove_no_symbolic_vote"
            ),
        })
    return {
        "sessions_checked": len(rows),
        "sessions_with_nominal_vote_records": sum(
            row["published_nominal_vote_records"] > 0 for row in rows
        ),
        "sessions_without_nominal_vote_records": sum(
            row["published_nominal_vote_records"] == 0 for row in rows
        ),
        "nominal_vote_records": sum(row["published_nominal_vote_records"] for row in rows),
        "pdfs_downloaded": sum(row["pdfs_downloaded"] for row in rows),
        "pdf_parse_errors": sum(row["pdf_parse_errors"] for row in rows),
        "scoreboards_consistent": sum(row["individual_scoreboards_consistent"] for row in rows),
        "by_session": rows,
    }



def extract_session_decisions(session_ementas: list[dict],
                              session_details: list[dict] | None = None) -> list[dict]:
    """Extrai cada resultado de votação sem incorporar referências de outras frases."""
    from html import unescape
    titles = {}
    for response in session_details or []:
        detail = response.get("payload") or {}
        if detail.get("id") is not None:
            titles[detail["id"]] = detail.get("titulo")
    decisions = []
    proposal_pattern = re.compile(
        r'<a[^>]+href="/propositura/(\d+)"[^>]*>(.*?)</a>', re.I | re.S
    )
    action_pattern = re.compile(r"\bcoloca em votação\b", re.I)
    outcome_pattern = re.compile(
        r"\bdeclara\s+(aprovad[oa]s?|rejeitad[oa]s?)\b", re.I
    )
    for response in session_ementas:
        rows = response.get("payload") or []
        if not isinstance(rows, list):
            continue
        for row in rows:
            raw = row.get("ementa") or ""
            matches = list(action_pattern.finditer(raw))
            for index, action in enumerate(matches):
                start = action.start()
                end = matches[index + 1].start() if index + 1 < len(matches) else len(raw)
                period = re.search(r"\.(?=\s+[A-ZÀ-Ú])", raw[start:end])
                if period:
                    end = start + period.end()
                segment = raw[start:end].strip()
                plain = unescape(re.sub(r"<[^>]+>", " ", segment))
                plain = " ".join(plain.split())
                outcome_match = outcome_pattern.search(plain)
                if not outcome_match:
                    continue
                # Matérias declaradas prejudicadas não são o objeto aprovado/rejeitado.
                proposal_segment = re.split(
                    r"(?i),?\s*restando\s+prejudicad[oa]s?\b", segment, maxsplit=1
                )[0]
                proposals = [
                    {"proposal_id": int(pid),
                     "reference": " ".join(unescape(label).split())}
                    for pid, label in proposal_pattern.findall(proposal_segment)
                ]
                normalized_outcome = outcome_match.group(1).lower()
                procedural = bool(re.search(
                    r"\brequerimento(?:s)?\s+(?:de|do)\s+m[eé]todo de vota[cç][aã]o"
                    r"|\brequerimento de prefer[eê]ncia",
                    plain, re.I
                ))
                decisions.append({
                    "session_id": row.get("idSessao"),
                    "session_title": titles.get(row.get("idSessao")),
                    "session_date": row.get("data"),
                    "speaker": row.get("nomeOrador") or row.get("nomeDeputado"),
                    "expedient": row.get("expediente"),
                    "description": plain,
                    "outcome": normalized_outcome,
                    "decision_type": "procedural" if procedural else "substantive_or_amendment",
                    "proposals": proposals,
                    "source": "official_session_ementa",
                    "nominal_individual_votes_available": False,
                })
    return decisions

def attach_proposal_metadata(session_decisions: list[dict],
                             proposal_details: list[dict]) -> list[dict]:
    """Anexa metadados oficiais da ficha sem inferir impacto territorial."""
    details_by_id = {}
    for item in proposal_details:
        response = item.get("detail_endpoint") or {}
        payload = response.get("payload") or {}
        proposal_id = payload.get("idProcesso", item.get("proposal_id"))
        if response.get("http_status") == 200 and isinstance(payload, dict):
            details_by_id[str(proposal_id)] = payload

    enriched = []
    for decision in session_decisions:
        row = dict(decision)
        proposals = []
        for proposal in decision.get("proposals", []):
            proposal = dict(proposal)
            detail = details_by_id.get(str(proposal.get("proposal_id")))
            if detail:
                proposal["official_metadata"] = {
                    "description": detail.get("descricao"),
                    "summary": detail.get("resumo"),
                    "process_type": detail.get("tipoProcesso"),
                    "process_number": detail.get("numeroProcesso"),
                    "process_year": detail.get("anoProcesso"),
                    "authors": [
                        {"name": author.get("nome"), "party": author.get("partido")}
                        for author in detail.get("autores") or []
                    ],
                    "indexers": [
                        indexer.get("txTesauro")
                        for indexer in detail.get("indexadores") or []
                    ],
                    "is_proposition": detail.get("flPropositura"),
                    "current_stage": detail.get("etapa"),
                    "latest_proceeding": detail.get("ultimaTramitacao"),
                    "became_law": detail.get("transformadoNorma"),
                    "law_description": detail.get("descricaoNorma"),
                    "has_plenary_votes": detail.get("flPossuiVotacaoPlenario"),
                    "has_committee_votes": detail.get("flPossuiVotacaoComissao"),
                }
            proposals.append(proposal)
        row["proposals"] = proposals
        enriched.append(row)
    return enriched


def collect_proposal_ids(session_decisions: list[dict],
                         normalized_voting_records: list[dict] | None = None,
                         limit: int = 12) -> list[int]:
    """Deduplica IDs de proposituras para consultar detalhes oficiais sem excesso de requisições."""
    ids = []
    seen = set()
    sources = [session_decisions or [], normalized_voting_records or []]
    for records in sources:
        for record in records:
            candidates = record.get("proposals", []) if "proposals" in record else []
            if record.get("proposal_id") is not None:
                candidates = [*candidates, {"proposal_id": record["proposal_id"]}]
            for candidate in candidates:
                value = candidate.get("proposal_id")
                try:
                    proposal_id = int(value)
                except (TypeError, ValueError):
                    continue
                if proposal_id not in seen:
                    seen.add(proposal_id)
                    ids.append(proposal_id)
                    if len(ids) >= limit:
                        return ids
    return ids

def probe_plenary_api(bundles: list[dict]) -> dict:
    host = "https://legis-api-portal-prd.al.sp.gov.br"
    api_bundle = next((b for b in bundles
                       if "sessao-plenaria-api" in b.get("url", "")), None)
    if not api_bundle:
        return {"status": "api_module_not_found"}
    local_today = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    start_date = (local_today - timedelta(days=4)).isoformat()
    end_date = local_today.isoformat()
    paginated = fetch_recent_session_pages(host, start_date, end_date)
    listing = paginated["pages"][0] if paginated["pages"] else {}
    result = {"session_search": listing, "session_search_window": {
                  key: value for key, value in paginated.items() if key != "pages"
              }, "session_details": [],
              "session_votes": [], "session_ementas": [], "vote_details": [], "voting_documents": []}
    records = paginated["records"]
    result["record_count_in_window"] = len(records)
    result["sample_record_keys"] = sorted(records[0].keys()) if records else []
    pdf_index = 0
    for record in records:
        session_id = next((record.get(key) for key in
                           ("id", "idSessao", "idSessaoPlenaria")
                           if record.get(key) is not None), None)
        if session_id is None:
            continue
        result["session_details"].append(
            fetch_json_probe(host + f"/sessoes-plenarias/{session_id}")
        )
        result["session_ementas"].append(
            fetch_json_probe(host + f"/sessoes-plenarias/{session_id}/ementa")
        )
        votes = fetch_json_probe(host + f"/sessoes-plenarias/{session_id}/votacoes")
        result["session_votes"].append(votes)
        vote_records = collect_session_records(votes.get("payload"))
        for vote in vote_records:
            vote_id = next((vote.get(key) for key in
                            ("id", "idVotacao", "idVotacaoPlenaria")
                            if vote.get(key) is not None), None)
            if vote_id is not None:
                result["vote_details"].append(
                    fetch_json_probe(host + f"/votacao/{vote_id}")
                )
            document_url = vote.get("urlArquivoPrincipal")
            if document_url and pdf_index < 30:
                pdf_index += 1
                document = fetch_pdf_probe(document_url, pdf_index)
                document["session_id"] = session_id
                document["proposal_id"] = vote.get("idProposicao")
                document["proposal_type"] = vote.get("tipoProposicao")
                document["proposal_number"] = vote.get("numeroProposicao")
                document["proposal_year"] = vote.get("anoProposicao")
                document["proposal_ementa"] = vote.get("ementaProposicao")
                document["vote_description"] = vote.get("descricao")
                result["voting_documents"].append(document)
    result["normalized_voting_records"] = build_normalized_voting_records(
        result["session_details"], result["voting_documents"]
    )
    result["session_decisions"] = extract_session_decisions(
        result["session_ementas"], result["session_details"]
    )
    result["proposal_detail_ids"] = collect_proposal_ids(
        result["session_decisions"], result["normalized_voting_records"], limit=50
    )
    result["proposal_details"] = [
        {
            "proposal_id": proposal_id,
            "detail_endpoint": fetch_json_probe(
                host + f"/processo/detalhes/principais/{proposal_id}"
            ),
            "linked_summary_endpoint": fetch_json_probe(
                host + f"/processo/resumos-com-links/lote?idsProcessos={proposal_id}"
            ),
        }
        for proposal_id in result["proposal_detail_ids"]
    ]
    result["session_decisions"] = attach_proposal_metadata(
        result["session_decisions"], result["proposal_details"]
    )
    result["coverage_summary"] = summarize_session_vote_coverage(
        result["session_details"], result["session_votes"],
        result["voting_documents"]
    )
    return result

def inspect() -> dict:
    index = fetch_page(SESSION_INDEX)
    voting = fetch_page(VOTING_PAGE)
    legacy = fetch_page(LEGACY_VOTING_PAGE)
    bundles = []
    seen = set()
    for page in (index, voting):
        for url in page.get("scripts", []):
            if url.endswith(".js") and url not in seen:
                seen.add(url)
                bundles.append(inspect_bundle(url))
    # Inspeciona módulos lazy-load relacionados a sessões e votações.
    chunk_urls = []
    for bundle in bundles:
        for path in bundle.get("referenced_js", []):
            if any(term in path.lower() for term in ("sessao-plenaria", "votacao-deputados", "proposicao-view", "processo-view", "documento-view", "topo-da-pesquisa", "ementas-com-links")):
                url = urljoin(BASE + "/legis-web-files/", path.split("/")[-1])
                if url not in seen:
                    seen.add(url)
                    chunk_urls.append(url)
    for url in chunk_urls[:12]:
        bundles.append(inspect_bundle(url))
    session_urls = []
    for item in index.get("session_links", []):
        match = re.search(r"(/sessao-plenaria/\d+/)", item["url"])
        if match:
            url = urljoin(BASE, match.group(1))
            if url not in session_urls:
                session_urls.append(url)
    details = [fetch_page(url) for url in session_urls[:5]]
    api_probe = probe_plenary_api(bundles)
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "scope": "diagnostic_only_no_telegram_no_repository_state_changes",
        "pages": {"session_index": index, "voting_tab": voting,
                  "legacy_voting_route": legacy, "recent_session_details": details},
        "javascript_bundles": bundles,
        "api_probe": api_probe,
    }


def main() -> int:
    report = inspect()
    output = Path("data/reports/plenario_probe.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    index = report["pages"]["session_index"]
    sessions = len(index.get("session_links", []))
    print(f"Sessões encontradas no HTML estático: {sessions}")
    print(f"Bundles JavaScript inspecionados: {len(report['javascript_bundles'])}")
    for bundle in report["javascript_bundles"]:
        print(f"Bundle: {bundle.get('http_status', bundle.get('status', 'unknown'))}; "
              f"strings relevantes: {len(bundle.get('relevant_strings', []))}")
    for key in ("voting_tab", "legacy_voting_route"):
        page = report["pages"][key]
        print(f"{key}: {page.get('http_status', page.get('status', 'unknown'))}; "
              f"URL final: {page.get('final_url', '-')}; links: {len(page.get('links', []))}")
    print(f"Relatório: {output}")
    return 0 if index.get("http_status") == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
