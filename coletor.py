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
from datetime import datetime, timezone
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
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(ZoneInfo("America/Sao_Paulo")).date()
    except (ValueError, OverflowError, OSError):
        # Alguns registros históricos podem conter datas fora do intervalo
        # suportado pelo datetime/timezone; ignorá-los não deve derrubar a fonte.
        pass
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value[:10], fmt).date()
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
}

def inspect_xml(payload: bytes, source_name: str) -> dict:
    """Inspeciona estrutura e extrai amostra de eventos recentes em parsing incremental."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    cutoff = today - timedelta(days=2)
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
                if event_date and event_date >= cutoff:
                    recent_records.append({
                        key: children.get(key, "")[:600]
                        for key in keep_fields
                    })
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
        "recent_event_samples": recent_records[:100],
    }

def fetch(name: str, url: str) -> dict:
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
    schema = inspect_xml(payload, name)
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
        print("Telegram não configurado: secrets ausentes; notificação ignorada.")
        return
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

def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    run = {"collected_at": utc_now(), "sources": [], "summary": {}}
    for name, url in SOURCES.items():
        try:
            item = fetch(name, url)
            print(f"[OK] {name}: {item['bytes']} bytes; changed={item['changed']}; records={item['xml_record_count']}")
        except Exception as exc:
            item = {"source": name, "url": url, "status": "error",
                    "error": f"{type(exc).__name__}: {exc}"}
            print(f"[ERRO] {name}: {item['error']}", file=sys.stderr)
        run["sources"].append(item)
    ok = sum(x["status"] == "ok" for x in run["sources"])
    failed = len(run["sources"]) - ok
    run["summary"] = {"total": len(SOURCES), "ok": ok, "failed": failed}
    report_path = REPORTS / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
    report_path.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    latest = REPORTS / "latest.json"
    latest.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    message = (f"Monitor ALESP — coleta {run['collected_at']}\n"
               f"Fontes: {ok}/{len(SOURCES)} OK; {failed} com erro.\n"
               f"Relatório: {report_path.name}")
    try:
        send_telegram(message)
    except Exception as exc:
        print(f"[ERRO] Telegram: {type(exc).__name__}: {exc}", file=sys.stderr)
        failed += 1
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
