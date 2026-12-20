#!/usr/bin/env python3
"""Coleta snapshots dos recursos estruturados oficiais da ALESP.

Cada fonte é isolada: uma falha não impede as demais. Os arquivos originais
são preservados em data/raw e os resultados da execução em data/reports.
"""
from __future__ import annotations
import hashlib
import io
import json
import os
import sys
import time
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
REPORTS = ROOT / "data" / "reports"
TIMEOUT = 90
HEADERS = {"User-Agent": "Monitor-ALESP/0.1 (public-interest open-data monitor)"}

SOURCES = {
    "proposituras": "https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/proposituras.xml",
    "autores": "https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/autores.xml",
    "deliberacoes_comissoes": "https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/deliberacoes-comissoes.xml",
    "votacoes_comissoes": "https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/votacoes-comissoes.xml",
    "tramitacao": "https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/tramitacao.xml",
    "reunioes_comissoes": "https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/reunioes-comissoes.xml",
    "pareceres": "https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/proposituras-pareceres.xml",
}

def utc_now():
    return datetime.now(timezone.utc).isoformat()

def parse_event_date(value: str):
    """Converte datas ISO ou brasileiras para data local de São Paulo."""
    from datetime import date
    from zoneinfo import ZoneInfo
    value = (value or "").strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.year < 1900 or parsed.year > datetime.now(ZoneInfo("America/Sao_Paulo")).year + 1:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(ZoneInfo("America/Sao_Paulo")).date()
    except (ValueError, OverflowError, OSError):
        # Alguns registros históricos podem conter datas fora do intervalo
        # suportado pelo datetime/timezone; ignorá-los não deve derrubar a fonte.
        pass
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(value[:10], fmt).date()
            if parsed.year < 1900 or parsed.year > datetime.now(ZoneInfo("America/Sao_Paulo")).year + 1:
                return None
            return parsed
        except (ValueError, OverflowError, OSError):
            continue
    return None

RECENT_DATE_FIELDS = {
    "proposituras": "dtPublicacao",
    "tramitacao": "data",
    "deliberacoes_comissoes": "dtReuniao",
    "reunioes_comissoes": "data",
    "pareceres": "dtEntrada",
}

RECENT_KEEP_FIELDS = {
    "proposituras": ("idDocumento", "ementa", "nroLegislativo", "anoLegislativo", "idNatureza", "dtPublicacao"),
    "tramitacao": ("idTramitacao", "idProcesso", "descricao", "data", "nrOrdem"),
    "deliberacoes_comissoes": ("deliberacao", "dtReuniao", "idProcesso", "idReuniao", "nrOrdem"),
    "reunioes_comissoes": ("situacao", "data", "idComissao", "idPauta", "idReuniao", "presidente", "nrConvocacao", "tipoConvocacao"),
    "pareceres": ("idParecerGeral", "idDocPrincipal", "tpParecer", "dtEntrada", "nrParecer", "nrAnoParecer", "dsParecer", "idComissao", "siglaComissao", "nmTipoParecer", "idDocumento", "nmArquivo", "caminho"),
    "votacoes_comissoes": ("idReuniao", "idComissao", "idProcesso", "idDeputado", "deputado", "voto"),
}

def inspect_xml(payload: bytes, source_name: str, recent_meeting_ids=None, target_date=None) -> dict:
    """Inspeciona XML e extrai todos os eventos recentes."""
    today = target_date or datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    cutoff = today if target_date else today - timedelta(days=2)
    recent_meeting_ids = set(recent_meeting_ids or [])
    date_field = RECENT_DATE_FIELDS.get(source_name)
    keep_fields = RECENT_KEEP_FIELDS.get(source_name, ())
    depth = 0
    root_tag = None
    record_tag = None
    record_count = 0
    sample_fields = []
    sample_records = []
    recent_records = []
    for event, elem in ET.iterparse(io.BytesIO(payload), events=("start", "end")):
        if event == "start":
            depth += 1
            if depth == 1:
                root_tag = elem.tag
            elif depth == 2 and record_tag is None:
                record_tag = elem.tag
            continue
        if depth == 2:
            record_count += 1
            children = {child.tag: (child.text or "").strip() for child in list(elem)}
            if not sample_fields:
                sample_fields = list(children)
            if len(sample_records) < 2:
                sample_records.append({k: v[:300] for k, v in children.items()})
            if date_field:
                event_date = parse_event_date(children.get(date_field, ""))
                if event_date and cutoff <= event_date <= today:
                    recent_records.append({
                        key: children.get(key, "")[:600]
                        for key in keep_fields
                    })
            elif source_name == "votacoes_comissoes" and children.get("idReuniao", "") in recent_meeting_ids:
                recent_records.append({key: children.get(key, "")[:300] for key in RECENT_KEEP_FIELDS["votacoes_comissoes"]})
            elem.clear()
        depth -= 1
    recent_records.sort(
        key=lambda item: parse_event_date(item.get(date_field, "")) or cutoff,
        reverse=True,
    )
    return {
        "xml_root": root_tag, "xml_record_tag": record_tag,
        "xml_record_count": record_count, "xml_sample_fields": sample_fields,
        "xml_sample_records": sample_records,
        "recent_window_start": cutoff.isoformat(),
        "recent_event_count": len(recent_records),
        "recent_event_samples": recent_records,
    }

def fetch(name: str, url: str, recent_meeting_ids=None, target_date=None) -> dict:
    started = time.monotonic()
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        payload = response.read()
        status = getattr(response, "status", 200)
        content_type = response.headers.get("Content-Type", "")
    if status != 200:
        raise RuntimeError(f"HTTP {status}")
    if not payload:
        raise RuntimeError("Resposta vazia")
    # Os recursos publicados como XML devem ser XML bem-formado.
    schema = inspect_xml(payload, name, recent_meeting_ids, target_date)
    digest = hashlib.sha256(payload).hexdigest()
    folder = RAW / name
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "latest.xml"
    previous_hash = None
    hash_file = folder / "latest.sha256"
    if hash_file.exists():
        previous_hash = hash_file.read_text(encoding="utf-8").strip()
    changed = digest != previous_hash
    # Atualização atômica para evitar snapshots truncados.
    temp = target.with_suffix(".xml.tmp")
    temp.write_bytes(payload)
    temp.replace(target)
    hash_file.write_text(digest + "\n", encoding="utf-8")
    return {
        "source": name, "url": url, "status": "ok",
        "http_status": status, "content_type": content_type,
        "bytes": len(payload), "sha256": digest, "changed": changed,
        **schema, "elapsed_seconds": round(time.monotonic()-started, 2),
        "snapshot": str(target.relative_to(ROOT)),
    }

def send_telegram(text: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        raise RuntimeError("Telegram não configurado: secrets TELEGRAM_BOT_TOKEN e/ou TELEGRAM_CHAT_ID ausentes.")
    import urllib.parse
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text[:3900], "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=data, headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Lê a resposta da API sem expor token ou URL autenticada nos logs.
        try:
            body = json.loads(exc.read().decode("utf-8"))
            detail = body.get("description") or body.get("error_code") or "sem detalhe"
        except Exception:
            detail = "resposta não interpretável"
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from None
    if not result.get("ok"):
        detail = result.get("description") or "sem detalhe"
        raise RuntimeError(f"Telegram recusou a mensagem: {detail}")
    message_id = result.get("result", {}).get("message_id")
    print(f"[OK] Telegram: mensagem aceita pela API (message_id={message_id})")

def build_alert_events(run: dict, target_date=None) -> list[dict]:
    by_name = {x.get("source"): x for x in run["sources"]}
    def rows(name):
        return by_name.get(name, {}).get("recent_event_samples", [])
    events = []
    for r in rows("proposituras"):
        key = "propositura:" + (r.get("idDocumento") or "")
        if not key.endswith(":"):
            events.append({"key":key,"date":r.get("dtPublicacao",""),"kind":"Nova propositura",
                "text":f"{r.get('nroLegislativo','?')}/{r.get('anoLegislativo','')} — {r.get('ementa','')} [documento {r.get('idDocumento')}]"})
    for r in rows("tramitacao"):
        desc = " ".join((r.get("descricao") or "").split())
        if not desc or "convertido para o formato digital" in desc.lower():
            continue
        key = "tramitacao:" + (r.get("idTramitacao") or "")
        if not key.endswith(":"):
            events.append({"key":key,"date":r.get("data",""),"kind":"Tramitação",
                "text":f"Processo {r.get('idProcesso','?')}: {desc} (ordem {r.get('nrOrdem','?')})"})
    for r in rows("deliberacoes_comissoes"):
        key = "deliberacao:" + ":".join([r.get("idReuniao",""),r.get("idProcesso",""),r.get("nrOrdem","")])
        if key != "deliberacao:::":
            events.append({"key":key,"date":r.get("dtReuniao",""),"kind":"Deliberação em comissão",
                "text":f"Processo {r.get('idProcesso','?')}: {r.get('deliberacao','')} (reunião {r.get('idReuniao','?')})"})
    for r in rows("reunioes_comissoes"):
        key = "reuniao:" + (r.get("idReuniao") or "")
        if not key.endswith(":"):
            events.append({"key":key,"date":r.get("data",""),"kind":"Reunião de comissão",
                "text":f"Reunião {r.get('idReuniao')}: {r.get('situacao','')}; comissão {r.get('idComissao','?')}; presidente {r.get('presidente','')}."})
    meeting_dates = {r.get("idReuniao"):r.get("data","") for r in rows("reunioes_comissoes")}
    grouped = {}
    for r in rows("votacoes_comissoes"):
        grouped.setdefault((r.get("idReuniao",""),r.get("idProcesso","")),[]).append(r)
    for (meeting, process), votes in grouped.items():
        counts = {}
        for v in votes:
            label = v.get("voto") or "Não informado"
            counts[label] = counts.get(label,0)+1
        summary = "; ".join(f"{k}: {v}" for k,v in sorted(counts.items()))
        names = "; ".join(f"{v.get('deputado','?')}: {v.get('voto','?')}" for v in votes[:10])
        events.append({"key":f"votacao:{meeting}:{process}","date":meeting_dates.get(meeting,""),
            "kind":"Votação em comissão","text":f"Processo {process}; reunião {meeting}. {summary}. Votos nominais: {names}"})
    today = target_date or datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    cutoff = today if target_date else today - timedelta(days=2)
    for r in rows("pareceres"):
        d = parse_event_date(r.get("dtEntrada",""))
        if d and cutoff <= d <= today:
            events.append({"key":"parecer:"+r.get("idParecerGeral","")+":"+r.get("idDocumento",""),
                "date":r.get("dtEntrada",""),"kind":"Parecer",
                "text":f"Processo {r.get('idDocPrincipal','?')}: {r.get('nmTipoParecer') or r.get('dsParecer') or 'parecer registrado'}; comissão {r.get('siglaComissao') or r.get('idComissao') or '?'}."})
    events.sort(key=lambda e:(parse_event_date(e["date"]) or cutoff,e["kind"]),reverse=True)
    return events


def send_telegram_batches(title: str, lines: list[str]) -> None:
    batches, current = [], title
    for line in lines:
        candidate = current + "\n\n" + line
        if len(candidate) > 3500 and current != title:
            batches.append(current)
            current = title + "\n\n" + line
        else:
            current = candidate
    if current:
        batches.append(current)
    for batch in batches:
        send_telegram(batch)


def classify_capital(text: str) -> str:
    """Filtro conservador para destinação/impacto identificável na capital."""
    import re, unicodedata
    norm = unicodedata.normalize("NFKD", " ".join((text or "").split()).lower())
    norm = "".join(ch for ch in norm if not unicodedata.combining(ch))
    explicit = re.search(r"municipio de sao paulo|cidade de sao paulo|capital paulista|prefeitura municipal de sao paulo|secretaria municipal de sao paulo|na capital(?: paulista)?|para a capital(?: paulista)?", norm)
    if re.search(r"voto de congratulacoes|congratulacoes|aniversario do municipio|homenagem", norm) and re.search(r"municipio de sao paulo|cidade de sao paulo|capital paulista", norm):
        return "homenagem_capital"
    if re.search(r"hu-usp|hospital universitario da usp", norm) or explicit:
        return "direto_capital"
    return "fora_capital"

def filter_capital_events(events: list[dict]) -> tuple[list[dict], dict]:
    """Restringe os alertas a pareceres, deliberações e votações ligados à capital.

    Proposituras recentes são usadas apenas como índice para reconhecer o
    documento de origem. Não são enviadas como alertas. Tramitações comuns e
    registros de reuniões, isoladamente, também não são eventos notificáveis.
    """
    import re
    selected = {}
    capital_proposituras = []
    for event in events:
        if event["kind"] != "Nova propositura":
            continue
        category = classify_capital(event.get("text", ""))
        match = re.search(r"documento\s+(\d+)", event.get("text", ""), re.I)
        if category in ("direto_capital", "homenagem_capital") and match:
            selected[match.group(1)] = category
            capital_proposituras.append({
                "key": event.get("key", ""),
                "date": event.get("date", ""),
                "classification": category,
                "text": event.get("text", ""),
            })

    allowed_kinds = {"Deliberação em comissão", "Votação em comissão", "Parecer"}
    filtered = []
    for event in events:
        if event.get("kind") not in allowed_kinds:
            continue
        text = event.get("text", "")
        category = classify_capital(text)
        process_match = re.search(r"Processo\s+(\d+)", text, re.I)
        linked_category = selected.get(process_match.group(1)) if process_match else None

        # Só incluir quando a ligação à capital for explícita no próprio
        # registro ou quando o identificador do documento/processo coincidir
        # com uma propositura cuja ementa já foi classificada para a capital.
        if category in ("direto_capital", "homenagem_capital"):
            event["capital_classification"] = category
            filtered.append(event)
        elif linked_category:
            event["capital_classification"] = linked_category
            filtered.append(event)

    return filtered, {
        "capital_direct": sum(e.get("capital_classification") == "direto_capital" for e in filtered),
        "capital_homage": sum(e.get("capital_classification") == "homenagem_capital" for e in filtered),
        "excluded_from_telegram": len(events) - len(filtered),
        "capital_proposituras_detected": len(capital_proposituras),
        "capital_propositura_candidates": capital_proposituras,
        "included_kinds": sorted(allowed_kinds),
        "criterion": "Somente pareceres, deliberações e votações em comissão com referência explícita à capital ou vínculo identificável com propositura classificada para a capital. Proposituras, tramitações e reuniões isoladas não são enviadas."
    }

def event_sort_key(event: dict, fallback_date):
    """Chave estável para ordenar alertas mesmo quando a data é inválida."""
    priority = {"Parecer": 0, "Deliberação em comissão": 1, "Votação em comissão": 2}
    return (
        priority.get(event.get("kind", ""), 9),
        parse_event_date(event.get("date", "")) or fallback_date,
    )


def sort_pending_events(events: list[dict], fallback_date):
    """Ordena alertas por prioridade editorial e data, sem depender de estado global.

    A ordenação é determinística: primeiro pareceres, depois deliberações e,
    por último, votações; dentro de cada tipo, os eventos mais antigos vêm antes.
    """
    return sorted(events, key=lambda event: event_sort_key(event, fallback_date))


def build_preview_message(run: dict, pending: list[dict], target_date=None) -> str:
    """Monta uma prévia sem transmitir nem marcar eventos como notificados."""
    ok = run.get("summary", {}).get("ok", 0)
    total = run.get("summary", {}).get("total", len(SOURCES))
    window = target_date.strftime("%d/%m/%Y") if target_date else "últimos 3 dias"
    lines = [
        "PRÉVIA — Monitor ALESP | CAPITAL DE SÃO PAULO",
        f"Janela: {window} (horário de São Paulo)",
        f"Fontes oficiais: {ok}/{total} OK",
        f"Eventos novos elegíveis: {len(pending)}",
    ]
    if pending:
        labels = {"Parecer": "PARECER RELEVANTE", "Deliberação em comissão": "DELIBERAÇÃO EM COMISSÃO", "Votação em comissão": "VOTAÇÃO EM COMISSÃO"}
        fallback_date = target_date or datetime.now(ZoneInfo("America/Sao_Paulo")).date()
        for event in sort_pending_events(pending, fallback_date):
            lines.append(f"[{labels.get(event['kind'], event['kind'].upper())}] {event['date']}: {event['text']}")
    else:
        lines.append("Nenhum parecer, deliberação ou votação elegível para a capital nesta janela.")
    candidates = run.get("capital_filter_summary", {}).get("capital_propositura_candidates", [])
    if candidates:
        lines.extend(["", "Proposituras identificadas para acompanhamento (não são alertas de votação):"])
        lines.extend(item.get("text", "") for item in candidates)
    lines.extend(["", "MODO PRÉVIA: nenhuma mensagem foi enviada ao Telegram e nenhum evento foi marcado como notificado."])
    return "\\n".join(lines)


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    state_dir = ROOT / "data" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    state_path = state_dir / "notified_events.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    except (OSError, json.JSONDecodeError):
        state = {}
    notified = set(state.get("keys", []))
    requested_date = os.getenv("MONITOR_TARGET_DATE", "").strip()
    target_date = datetime.strptime(requested_date, "%Y-%m-%d").date() if requested_date else None
    run = {"collected_at":utc_now(),"target_date":target_date.isoformat() if target_date else None,"sources":[],"summary":{}}
    recent_meeting_ids = []
    order = [(n,u) for n,u in SOURCES.items() if n != "votacoes_comissoes"]
    order.append(("votacoes_comissoes",SOURCES["votacoes_comissoes"]))
    for name,url in order:
        try:
            item = fetch(name,url,recent_meeting_ids,target_date)
            print(f"[OK] {name}: {item['bytes']} bytes; registros={item['xml_record_count']}; recentes={item['recent_event_count']}")
            if name == "reunioes_comissoes":
                recent_meeting_ids = [x.get("idReuniao") for x in item.get("recent_event_samples",[]) if x.get("idReuniao")]
        except Exception as exc:
            item = {"source":name,"url":url,"status":"error","error":f"{type(exc).__name__}: {exc}"}
            print(f"[ERRO] {name}: {item['error']}",file=sys.stderr)
        run["sources"].append(item)
    ok = sum(x["status"]=="ok" for x in run["sources"])
    failed = len(SOURCES)-ok
    events = build_alert_events(run,target_date)
    capital_events, capital_filter_summary = filter_capital_events(events)
    pending = [e for e in capital_events if e["key"] not in notified]
    run["summary"] = {"total":len(SOURCES),"ok":ok,"failed":failed,"recent_events_total":len(events),
        "new_events_to_notify":len(pending),"recent_window_days":1 if target_date else 3,"recent_window_start":target_date.isoformat() if target_date else None,"recent_window_timezone":"America/Sao_Paulo"}
    run["capital_filter_summary"] = capital_filter_summary
    run["capital_events"] = capital_events
    run["alert_summary"] = {
        "events_by_type":{k:sum(1 for e in capital_events if e["kind"]==k) for k in sorted({e["kind"] for e in capital_events})},
        "pending_by_type":{k:sum(1 for e in pending if e["kind"]==k) for k in sorted({e["kind"] for e in pending})}}
    report_path = REPORTS / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+".json")
    report_path.write_text(json.dumps(run,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (REPORTS/"latest.json").write_text(json.dumps(run,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    preview_only = os.getenv("MONITOR_PREVIEW_ONLY", "").strip().lower() in {"1", "true", "yes", "sim"}
    if preview_only:
        preview = build_preview_message(run, pending, target_date)
        run["preview_only"] = True
        run["preview_message"] = preview
        serialized = json.dumps(run, ensure_ascii=False, indent=2) + "\\n"
        (REPORTS / "latest.json").write_text(serialized, encoding="utf-8")
        report_path.write_text(serialized, encoding="utf-8")
        (REPORTS / "preview_latest.txt").write_text(preview + "\\n", encoding="utf-8")
        print("\\n" + preview)
    else:
        try:
            if pending:
                title = f"Monitor ALESP — CAPITAL DE SÃO PAULO\\nJanela: {target_date.strftime('%d/%m/%Y') if target_date else 'últimos 3 dias'} (horário de São Paulo)\\n{len(pending)} eventos novos; fontes OK: {ok}/{len(SOURCES)}."
                labels = {"Parecer": "PARECER RELEVANTE", "Deliberação em comissão": "DELIBERAÇÃO EM COMISSÃO", "Votação em comissão": "VOTAÇÃO EM COMISSÃO"}
                fallback_date = target_date or datetime.now(ZoneInfo("America/Sao_Paulo")).date()
                ordered = sort_pending_events(pending, fallback_date)
                send_telegram_batches(title, [f"[{labels.get(e['kind'], e['kind'].upper())}] {e['date']}: {e['text']}" for e in ordered])
                notified.update(e["key"] for e in pending)
                state_path.write_text(json.dumps({"updated_at":utc_now(),"keys":sorted(notified)[-20000:]},ensure_ascii=False,indent=2)+"\\n",encoding="utf-8")
            else:
                send_telegram(f"Monitor ALESP — coleta {run['collected_at']}\\nJanela: {target_date.strftime('%d/%m/%Y') if target_date else 'últimos 3 dias'} (horário de São Paulo).\\nFontes: {ok}/{len(SOURCES)} OK; {failed} com erro.\\nNenhum evento novo da capital nessa janela.\\nRelatório: {report_path.name}")
        except Exception as exc:
            print(f"[ERRO] Telegram: {type(exc).__name__}: {exc}",file=sys.stderr)
            failed += 1
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
