#!/usr/bin/env python3
"""Audita votações nominais da CMSP a partir dos HTMLs oficiais."""
from html.parser import HTMLParser
from urllib.request import Request, urlopen
from urllib.parse import quote
from pathlib import Path
import json
import re

BASE = "https://splegispdarmazenamento.blob.core.windows.net/containersip/"
DATES = ["16_12_2026", "17_12_2026", "18_12_2026", "19_12_2026"]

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
        self.capture = None
    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
        elif tag in ("p", "label", "pre"):
            self.capture = (tag, [])
    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data.strip())
        if self.capture is not None:
            self.capture[1].append(data.strip())
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join(x for x in self.cell if x))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if any(self.row):
                self.rows.append(self.row)
            self.row = None
        elif self.capture is not None and self.capture[0] == tag:
            value = " ".join(x for x in self.capture[1] if x)
            if tag == "p":
                self.paragraphs.append(value)
            elif tag == "label":
                self.labels.append(value)
            elif tag == "pre":
                self.pre.append(value)
            self.capture = None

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
    except Exception as exc:
        return {"app_id": app_id, "label": label, "url": url, "status": "fetch_error", "error": str(exc)}
    html = raw.decode("utf-8-sig", errors="replace")
    parser = DetailParser()
    parser.feed(html)
    rows = [r for r in parser.rows if len(r) >= 3 and r[0].lower() != "vereadores"]
    votes = [{"vereador":r[0], "partido":r[1], "voto":r[2]} for r in rows]
    summary = {}
    for item in parser.labels:
        m = re.match(r"(Sim|Não|Abstenção|Ausente)\s*-\s*(\d+)", item, re.I)
        if m:
            summary[m.group(1)] = int(m.group(2))
    result = next((x.split(":",1)[1].strip() for x in parser.paragraphs if x.lower().startswith("resultado da votação:")), None)
    title = parser.paragraphs[0] if parser.paragraphs else label
    return {
        "app_id": app_id, "label": label, "url": url, "status": "ok",
        "date": next((x.split(":",1)[1].strip() for x in parser.paragraphs if x.lower().startswith("data:")), date_key),
        "title": title, "result": result, "summary": summary,
        "vote_count": len(votes), "votes": votes, "notes": parser.pre,
        "summary_matches_detail": (not summary) or all(sum(1 for v in votes if v["voto"].lower()==k.lower()) == n for k,n in summary.items())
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
    except Exception as exc:
        daily_status.append({"date": date_key, "status": "fetch_error", "error": str(exc)})

out = {
    "source": BASE,
    "daily_status": daily_status,
    "nominal_votes_found": len(records),
    "details_ok": sum(1 for r in records if r["status"] == "ok"),
    "details_failed": sum(1 for r in records if r["status"] != "ok"),
    "records": records,
}
path = Path("data/camara/raw/votacoes_nominais_audit.json")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=2)[:50000])
