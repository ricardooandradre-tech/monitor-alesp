#!/usr/bin/env python3
"""Inspeciona HTML, atributos e scripts da página pública de votações."""
from html.parser import HTMLParser
from urllib.request import Request, urlopen
from pathlib import Path
import json
import re

URL = "https://splegispdarmazenamento.blob.core.windows.net/containersip/Votacoes.html"

class Inspector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []
        self.script_sources = []
        self.inline_scripts = []
        self._anchor = None
        self._script = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            self._anchor = {"tag": tag, "attrs": a, "text": ""}
        if tag == "script":
            if a.get("src"):
                self.script_sources.append(a["src"])
            else:
                self._script = []
        if tag in ("a", "li", "div", "ul", "button", "input"):
            selected = {k: v for k, v in a.items()
                        if k in ("id", "class", "href", "onclick", "data-id",
                                 "data-url", "data-file", "role", "title")}
            if selected and len(self.elements) < 250:
                self.elements.append({"tag": tag, "attrs": selected})

    def handle_endtag(self, tag):
        if tag == "a" and self._anchor is not None:
            self.elements.append(self._anchor)
            self._anchor = None
        if tag == "script" and self._script is not None:
            self.inline_scripts.append("".join(self._script))
            self._script = None

    def handle_data(self, data):
        if self._anchor is not None:
            self._anchor["text"] += data.strip()[:200]
        if self._script is not None:
            self._script.append(data)

req = Request(URL, headers={"User-Agent": "Monitor-Legislativo-SP/0.1"})
with urlopen(req, timeout=60) as response:
    raw = response.read()
html = raw.decode("utf-8-sig", errors="replace")
parser = Inspector()
parser.feed(html)

patterns = (r"(?i).{0,180}\.xml.{0,220}",
            r"(?i).{0,180}(?:ajax|jstree|treeview|download|arquivo|votacao).{0,220}",
            r"(?i).{0,180}(?:\.ashx|\.asmx|\.json|\.zip).{0,220}")
snippets = []
for pattern in patterns:
    for match in re.finditer(pattern, html):
        snippet = re.sub(r"\s+", " ", match.group(0)).strip()
        if snippet not in snippets:
            snippets.append(snippet)
        if len(snippets) >= 120:
            break

out = {
    "url": URL,
    "http_bytes": len(raw),
    "script_sources": parser.script_sources,
    "inline_script_count": len(parser.inline_scripts),
    "inline_script_excerpt": [x[:5000] for x in parser.inline_scripts if x.strip()][:12],
    "interesting_elements": parser.elements[:250],
    "resource_snippets": snippets[:120],
}
path = Path("data/camara/raw/votacoes_page_inspection.json")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=2)[:30000])
