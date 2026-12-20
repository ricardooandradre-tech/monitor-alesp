#!/usr/bin/env python3
"""Coleta registros publicados no SPRegistro, fonte oficial das notas taquigráficas."""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

BASE = "https://spregistroconsulta.saopaulo.sp.leg.br"
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "camara" / "raw"
REPORTS = ROOT / "data" / "camara" / "reports"
OUTPUT = RAW / "spregistro_audit.json"
TZ = ZoneInfo("America/Sao_Paulo")
HEADERS = {"User-Agent": "Monitor-Legislativo-SP/0.1 (public-interest monitor)"}


def fetch(url: str) -> bytes:
    request = Request(url, headers=HEADERS)
    with urlopen(request, timeout=60) as response:
        return response.read()


class IndexParser(HTMLParser):
    """Extrai links de notas taquigráficas e o texto da linha/contêiner próximo."""
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.link = None
        self.fallback_links = []
        self.context_parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "tr" and self.row is None:
            self.row = {"parts": [], "links": []}
        if tag == "a":
            self.link = {"href": attrs.get("href", ""), "parts": []}

    def handle_data(self, data):
        value = data.strip()
        if not value:
            return
        self.context_parts.append(value)
        if self.row is not None:
            self.row["parts"].append(value)
        if self.link is not None:
            self.link["parts"].append(value)

    def handle_endtag(self, tag):
        if tag == "a" and self.link is not None:
            link = {
                "href": self.link["href"],
                "text": " ".join(self.link["parts"]).strip(),
                "context": " ".join(self.context_parts).strip(),
            }
            self.fallback_links.append(link)
            self.context_parts = []
            if self.row is not None:
                self.row["links"].append(link)
            self.link = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.skip_depth += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self.skip_depth:
            self.skip_depth -= 1
        elif tag in {"p", "div", "br", "tr", "h1", "h2", "h3", "li"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip_depth and data.strip():
            self.parts.append(data.strip())


def parse_index(html_text: str, year: int, month: int) -> list[dict]:
    parser = IndexParser()
    parser.feed(html_text)
    rows = []
    row_links = set()
    for row in parser.rows:
        for link in row["links"]:
            rows.append({"parts": row["parts"], "links": [link]})
            row_links.add(link.get("href", ""))
    for link in parser.fallback_links:
        if link.get("href", "") not in row_links:
            rows.append({"parts": [], "links": [link]})
    records = []
    seen = set()
    for row in rows:
        for link in row["links"]:
            href = link.get("href", "")
            if "/Home/Html/" not in href:
                continue
            text = re.sub(r"\s+", " ", " ".join(row["parts"]) or link.get("context", "")).strip()
            date_match = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", text)
            if not date_match:
                continue
            try:
                event_date = datetime.strptime(date_match.group(1), "%d/%m/%Y").date()
            except ValueError:
                continue
            session_match = re.search(
                r"\b(\d+\s*(?:ª|a)?\s*Sess[aã]o\s+(?:Ordin[aá]ria|Extraordin[aá]ria|Solene|Permanente))\b",
                text,
                re.I,
            )
            session = session_match.group(1) if session_match else text
            url = href if href.startswith("http") else BASE + href
            if url in seen:
                continue
            seen.add(url)
            records.append({
                "date": event_date.isoformat(),
                "session": session,
                "index_text": text,
                "transcript_url": url,
                "index_url": f"{BASE}/Home/Evento?ano={year}&mes={month}",
                "status": "published",
            })
    return sorted(records, key=lambda item: (item["date"], item["session"]))


def parse_transcript(html_text: str) -> dict:
    parser = TextParser()
    parser.feed(html_text)
    text = re.sub(r"[ \t]+", " ", "".join(parser.parts))
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    speakers = []
    for line in text.splitlines():
        line = line.strip()
        match = re.match(
            r"^(?:O SR\.|A SRA\.)\s+(.{2,100}?)(?:\s*\(|\s*[–—-]\s*)",
            line,
        )
        if not match:
            continue
        label = re.sub(r"\s+", " ", match.group(1)).strip(" .:-")
        if label.casefold() in {"presidente", "secretário", "secretaria"}:
            parenthetical = re.search(r"\(([^)]{2,100})\)", line)
            if not parenthetical:
                continue
            name = re.split(r"\s*[–—-]\s*", parenthetical.group(1), maxsplit=1)[0]
        else:
            name = label
        name = re.sub(r"^(?:VEREADOR(?:A)?|DEPUTADO(?:A)?|SR\.|SRA\.)\s+", "", name, flags=re.I)
        name = re.sub(r"\s+", " ", name).strip(" .:-")
        if name and name.casefold() not in {"presidente", "secretário", "secretaria"} and name not in speakers:
            speakers.append(name)
    return {
        "text": text,
        "characters": len(text),
        "speakers": speakers,
        "excerpt": text[:2500],
    }


def collect(start: date, end: date) -> dict:
    months = []
    cursor = date(start.year, start.month, 1)
    last = date(end.year, end.month, 1)
    while cursor <= last:
        months.append((cursor.year, cursor.month))
        cursor = date(cursor.year + (cursor.month == 12), (cursor.month % 12) + 1, 1)

    records = []
    source_status = []
    for year, month in months:
        url = f"{BASE}/Home/Evento?ano={year}&mes={month}"
        try:
            page = fetch(url).decode("utf-8-sig", errors="replace")
            found = parse_index(page, year, month)
            source_status.append({"year": year, "month": month, "status": "ok", "records": len(found), "url": url})
            records.extend(item for item in found if start <= date.fromisoformat(item["date"]) <= end)
        except Exception as exc:
            source_status.append({"year": year, "month": month, "status": "error", "error": str(exc), "url": url})

    for record in records:
        try:
            html_text = fetch(record["transcript_url"]).decode("utf-8-sig", errors="replace")
            parsed = parse_transcript(html_text)
            raw_path = RAW / "spregistro" / f"{record['date']}_{record['session'].replace(' ', '_')}.txt"
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_text(parsed["text"], encoding="utf-8")
            record.update({
                "transcript_status": "ok",
                "transcript_characters": parsed["characters"],
                "speakers": parsed["speakers"],
                "excerpt": parsed["excerpt"],
                "raw_text_file": str(raw_path.relative_to(ROOT)),
            })
        except Exception as exc:
            record.update({"transcript_status": "error", "transcript_error": str(exc)})

    return {
        "generated_at": datetime.now(TZ).isoformat(),
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "sources": source_status,
        "records": records,
        "published_count": len(records),
        "transcripts_ok": sum(1 for item in records if item.get("transcript_status") == "ok"),
        "note": (
            "A ausência de transcrição significa apenas que não foi localizada/publicada "
            "na consulta realizada; não comprova ausência de sessão ou debate."
        ),
    }


def main() -> int:
    today = datetime.now(TZ).date()
    start = today - timedelta(days=30)
    result = collect(start, today)
    RAW.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "published_count": result["published_count"],
        "transcripts_ok": result["transcripts_ok"],
        "source_status": result["sources"],
        "telegram_sent": False,
    }, ensure_ascii=False, indent=2))
    return 0 if all(source["status"] == "ok" for source in result["sources"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
