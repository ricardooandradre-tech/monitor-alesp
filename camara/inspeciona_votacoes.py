#!/usr/bin/env python3
"""Audita votações nominais da CMSP a partir dos HTMLs oficiais."""
from html.parser import HTMLParser
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import quote
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import os
import json
import re
import unicodedata

BASE = "https://splegispdarmazenamento.blob.core.windows.net/containersip/"
# Janela móvel baseada na data local de São Paulo; ajuste via CAMARA_VOTING_DAYS.
try:
    WINDOW_DAYS = int(os.getenv("CAMARA_VOTING_DAYS", "4"))
except ValueError:
    WINDOW_DAYS = 4
WINDOW_DAYS = max(1, min(WINDOW_DAYS, 14))
today_sp = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
DATES = [
    (today_sp - timedelta(days=offset)).strftime("%d_%m_%Y")
    for offset in reversed(range(WINDOW_DAYS))
]

def get(url):
    req = Request(url, headers={"User-Agent": "Monitor-Legislativo-SP/0.1"})
    with urlopen(req, timeout=60) as response:
        return response.read()

class IndexParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.current = None
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.current = {"attrs": dict(attrs), "text": ""}
    def handle_data(self, data):
        if self.current is not None:
            self.current["text"] += data.strip()
    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            self.links.append(self.current)
            self.current = None

class DetailParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None
        self.paragraphs, self.labels, self.pre = [], [], []
        self.capture_stack = []
    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
        elif tag in ("p", "label", "pre"):
            self.capture_stack.append({"tag": tag, "parts": []})
    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data.strip())
        for capture in self.capture_stack:
            if data.strip():
                capture["parts"].append(data.strip())
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join(x for x in self.cell if x))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if any(self.row):
                self.rows.append(self.row)
            self.row = None
        elif tag in ("p", "label", "pre"):
            for index in range(len(self.capture_stack) - 1, -1, -1):
                if self.capture_stack[index]["tag"] == tag:
                    capture = self.capture_stack.pop(index)
                    value = " ".join(capture["parts"])
                    if tag == "p":
                        self.paragraphs.append(value)
                    elif tag == "label":
                        self.labels.append(value)
                    else:
                        self.pre.append(value)
                    break

def parse_detail(date_key, app_id, label):
    parts = app_id.split("-")
    if len(parts) != 5:
        return {"app_id": app_id, "status": "invalid_app_id"}
    vote_kind, date_part, session, session_number, vote_id = parts
    filename = "VOTACOES_" + "_".join([
        date_part, quote(session, safe=""), quote(session_number, safe=""),
        quote(vote_kind, safe=""), quote(vote_id, safe="")
    ]) + ".html"
    url = BASE + filename
    try:
        raw = get(url)
    except HTTPError as exc:
        status = "not_found" if exc.code == 404 else "fetch_error"
        return {"app_id": app_id, "label": label, "url": url, "status": status, "http_status": exc.code, "error": str(exc)}
    except Exception as exc:
        return {"app_id": app_id, "label": label, "url": url, "status": "fetch_error", "error": str(exc)}
    html = raw.decode("utf-8-sig", errors="replace")
    parser = DetailParser()
    parser.feed(html)
    rows = [r for r in parser.rows if len(r) >= 3 and r[0].lower() != "vereadores"]
    votes = [{"vereador":r[0], "partido":r[1], "voto":r[2]} for r in rows]
    def normalize(value):
        value = unicodedata.normalize("NFKD", value.casefold())
        return "".join(ch for ch in value if not unicodedata.combining(ch)).strip()

    vote_aliases = {
        "sim": "Sim", "nao": "Não", "abstencao": "Abstenção",
        "ausente": "Ausente", "obstrucao": "Obstrução",
    }
    summary = {}
    for item in parser.labels:
        m = re.match(r"\s*(Sim|Não|Abstenção|Ausente|Obstrução)\s*[-:]\s*(\d+)\s*$", item, re.I)
        if m:
            summary[vote_aliases[normalize(m.group(1))]] = int(m.group(2))

    vote_counts = {}
    unknown_votes = []
    for vote in votes:
        key = vote_aliases.get(normalize(vote["voto"]))
        if key:
            vote_counts[key] = vote_counts.get(key, 0) + 1
        else:
            unknown_votes.append(vote["voto"])

    summary_total = sum(summary.values())
    detail_total = len(votes)
    missing_summary_categories = sorted(set(vote_counts) - set(summary))
    extra_summary_categories = sorted(set(summary) - set(vote_counts))
    mismatches = {
        key: {"summary": summary.get(key, 0), "detail": vote_counts.get(key, 0)}
        for key in sorted(set(summary) | set(vote_counts))
        if summary.get(key, 0) != vote_counts.get(key, 0)
    }
    names = [normalize(v["vereador"]) for v in votes]
    duplicate_names = sorted({name for name in names if names.count(name) > 1})

    if not summary or not votes:
        consistency_status = "insufficient_data"
    elif mismatches or summary_total != detail_total or unknown_votes or duplicate_names:
        consistency_status = "mismatch"
    else:
        consistency_status = "match"

    result = next((x.split(":",1)[1].strip() for x in parser.paragraphs if x.lower().startswith("resultado da votação:")), None)
    title = parser.paragraphs[0] if parser.paragraphs else label
    return {
        "app_id": app_id, "label": label, "url": url, "status": "ok",
        "date": next((x.split(":",1)[1].strip() for x in parser.paragraphs if x.lower().startswith("data:")), date_key),
        "title": title, "result": result, "summary": summary, "summary_labels_raw": parser.labels,
        "summary_total": summary_total, "vote_count": detail_total,
        "vote_counts_from_detail": vote_counts,
        "missing_summary_categories": missing_summary_categories,
        "extra_summary_categories": extra_summary_categories,
        "count_mismatches": mismatches,
        "unknown_vote_labels": unknown_votes,
        "duplicate_voter_names": duplicate_names,
        "consistency_status": consistency_status,
        "summary_matches_detail": consistency_status == "match",
        "votes": votes, "notes": parser.pre,
    }

records = []
daily_status = []
for date_key in DATES:
    daily_url = BASE + f"VOTACOES_{date_key}.html"
    try:
        daily_raw = get(daily_url)
        daily_html = daily_raw.decode("utf-8-sig", errors="replace")
        index = IndexParser()
        index.feed(daily_html)
        entries = []
        for link in index.links:
            app_id = link["attrs"].get("data_app_id")
            if app_id and app_id != "NULL":
                entries.append((app_id, link["text"]))
        daily_status.append({"date": date_key, "status": "ok", "bytes": len(daily_raw), "entries": len(entries)})
        for app_id, label in entries:
            record = parse_detail(date_key, app_id, label)
            record["index_date"] = date_key
            records.append(record)
    except HTTPError as exc:
        status = "not_found" if exc.code == 404 else "fetch_error"
        daily_status.append({"date": date_key, "status": status, "http_status": exc.code, "error": str(exc)})
    except Exception as exc:
        daily_status.append({"date": date_key, "status": "fetch_error", "error": str(exc)})

consistency_counts = {}
for record in records:
    key = record.get("consistency_status", record.get("status", "unknown"))
    consistency_counts[key] = consistency_counts.get(key, 0) + 1

out = {
    "source": BASE,
    "daily_status": daily_status,
    "nominal_votes_found": len(records),
    "details_ok": sum(1 for r in records if r["status"] == "ok"),
    "details_failed": sum(1 for r in records if r["status"] == "fetch_error"),
    "consistency_counts": consistency_counts,
    "records_summary": [
        {k: r.get(k) for k in ("app_id", "label", "status", "date", "title", "result",
                               "summary", "summary_total", "vote_count",
                               "vote_counts_from_detail", "consistency_status",
                               "count_mismatches", "unknown_vote_labels",
                               "duplicate_voter_names", "error")}
        for r in records
    ],
    "records": records,
}
path = Path("data/camara/raw/votacoes_nominais_audit.json")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({k: v for k, v in out.items() if k != "records"}, ensure_ascii=False, indent=2))
