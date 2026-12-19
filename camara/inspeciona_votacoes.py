#!/usr/bin/env python3
"""Inspeciona votação nominal individual a partir do índice oficial diário."""
from html.parser import HTMLParser
from urllib.request import Request, urlopen
from pathlib import Path
from urllib.parse import quote
import json
import re

BASE = "https://splegispdarmazenamento.blob.core.windows.net/containersip/"
DATE = "17_12_2026"
SESSION = "Extraordinária"
SESSION_NUMBER = "106"
VOTE_ID = "3212"
VOTE_KIND = "Nominal"

def get(url):
    req = Request(url, headers={"User-Agent": "Monitor-Legislativo-SP/0.1"})
    with urlopen(req, timeout=60) as response:
        return response.read()

class Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self._row = None
        self._cell = None
    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data.strip())
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join(x for x in self._cell if x))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if any(self._row):
                self.rows.append(self._row)
            self._row = None

daily_url = BASE + f"VOTACOES_{DATE}.html"
daily_raw = get(daily_url)
daily_html = daily_raw.decode("utf-8-sig", errors="replace")

# O JS da página monta o nome usando data, sessão, número, tipo e identificador.
detail_name = f"VOTACOES_{DATE}_{quote(SESSION, safe='')}_{SESSION_NUMBER}_{VOTE_KIND}_{VOTE_ID}.html"
detail_url = BASE + detail_name
detail_raw = get(detail_url)
detail_html = detail_raw.decode("utf-8-sig", errors="replace")
parser = Parser()
parser.feed(detail_html)

out = {
    "daily_url": daily_url,
    "daily_bytes": len(daily_raw),
    "detail_url": detail_url,
    "detail_bytes": len(detail_raw),
    "detail_html_excerpt": detail_html[:30000],
    "table_rows": parser.rows[:500],
    "voter_names": sorted(set(re.findall(r"(?i)(?:vereador|ver\.)\s*[^<\r\n]{2,100}", detail_html))),
    "has_vote_words": bool(re.search(r"(?i)sim|não|abstenção|ausente|favorável|contrário", detail_html)),
}
path = Path("data/camara/raw/votacao_nominal_17_12_2026.json")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=2)[:40000])
