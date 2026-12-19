#!/usr/bin/env python3
"""Inspeciona arquivos diários da fonte oficial de votações da CMSP."""
from html.parser import HTMLParser
from urllib.request import Request, urlopen
from pathlib import Path
from urllib.parse import urljoin
import json
import re

BASE = "https://splegispdarmazenamento.blob.core.windows.net/containersip/"
PAGE = urljoin(BASE, "Votacoes.html")
DATE = "17_12_2026"

class Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []
        self.current = None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            self.current = {"tag": tag, "attrs": a, "text": ""}
        elif tag in ("iframe", "object", "embed", "source"):
            self.items.append({"tag": tag, "attrs": a})
    def handle_data(self, data):
        if self.current is not None:
            self.current["text"] += data.strip()[:300]
    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            self.items.append(self.current)
            self.current = None

def get(url):
    req = Request(url, headers={"User-Agent": "Monitor-Legislativo-SP/0.1"})
    with urlopen(req, timeout=60) as response:
        return response.read()

raw = get(PAGE)
html = raw.decode("utf-8-sig", errors="replace")
daily_name = f"VOTACOES_{DATE}.html"
daily_url = urljoin(BASE, daily_name)
daily_raw = get(daily_url)
daily_html = daily_raw.decode("utf-8-sig", errors="replace")
parser = Parser()
parser.feed(daily_html)

# Captura referências explícitas a documentos e recursos no HTML diário.
resource_patterns = [
    r'(?i)[^"\']+\.xml(?:\?[^"\']*)?',
    r'(?i)[^"\']+\.pdf(?:\?[^"\']*)?',
    r'(?i)[^"\']+\.(?:zip|json|ashx|asmx)(?:\?[^"\']*)?',
]
matches = []
for pattern in resource_patterns:
    matches.extend(re.findall(pattern, daily_html))

scripts = re.findall(r'<script[^>]+src=["\']([^"\']+)', html, flags=re.I)
script_urls = [urljoin(PAGE, x) for x in scripts]
sip3_url = next((u for u in script_urls if u.lower().endswith("sip3.js")), None)
sip3_text = get(sip3_url).decode("utf-8-sig", errors="replace") if sip3_url else ""

out = {
    "page_url": PAGE,
    "daily_url": daily_url,
    "daily_bytes": len(daily_raw),
    "daily_html_excerpt": daily_html[:20000],
    "daily_links": parser.items[:500],
    "resource_matches": matches[:300],
    "sip3_url": sip3_url,
    "sip3_excerpt": sip3_text[:30000],
}
path = Path("data/camara/raw/votacoes_daily_inspection.json")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=2)[:40000])
