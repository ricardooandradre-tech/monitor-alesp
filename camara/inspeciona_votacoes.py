#!/usr/bin/env python3
"""Inspeciona a página pública de votações e identifica os recursos usados pela interface."""
from html.parser import HTMLParser
from urllib.request import Request, urlopen
from pathlib import Path
import json

URL = "https://splegispdarmazenamento.blob.core.windows.net/containersip/Votacoes.html"
class Inspector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]
        self.scripts=[]
        self.iframes=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag == "a" and a.get("href"):
            self.links.append({"text": "", "href": a["href"]})
        elif tag == "script" and a.get("src"):
            self.scripts.append(a["src"])
        elif tag == "iframe" and a.get("src"):
            self.iframes.append(a["src"])
    def handle_data(self, data):
        if self.links and not self.links[-1]["text"]:
            self.links[-1]["text"]=data.strip()[:120]

req=Request(URL,headers={"User-Agent":"Monitor-Legislativo-SP/0.1"})
with urlopen(req,timeout=60) as response:
    raw=response.read()
html=raw.decode("utf-8-sig",errors="replace")
parser=Inspector()
parser.feed(html)
interesting=[x for x in parser.links if any(k in (x["href"]+" "+x["text"]).lower() for k in ("xml","vot","download","baixar","sessao","sessão"))]
out={"url":URL,"http_bytes":len(raw),"script_sources":parser.scripts,"iframes":parser.iframes,"interesting_links":interesting,"html_excerpt":html[:12000]}
path=Path("data/camara/raw/votacoes_page_inspection.json")
path.parent.mkdir(parents=True,exist_ok=True)
path.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(out,ensure_ascii=False,indent=2)[:18000])
