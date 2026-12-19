#!/usr/bin/env python3
"""Diagnóstico somente de leitura das páginas oficiais de sessões e votações plenárias da ALESP.

Não envia alertas nem altera o coletor principal. Registra URLs, redirecionamentos,
links e scripts encontrados para identificar fontes oficiais reutilizáveis.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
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
            links.append({
                "text": " ".join(item["text"].split())[:240],
                "url": urljoin(base_url, href),
            })
    return {
        "title": " ".join(x for x in parser.title_text if x),
        "links": links,
        "scripts": [urljoin(base_url, src) for src in parser.scripts],
    }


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
            "requested_url": url,
            "final_url": final_url,
            "http_status": status,
            "content_type": content_type,
            "bytes": len(body),
            "title": parsed["title"],
            "links": parsed["links"][:250],
            "scripts": parsed["scripts"][:100],
            "session_links": [
                link for link in parsed["links"]
                if re.search(r"/sessao-plenaria/\d+/", link["url"])
            ],
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "requested_url": url,
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
        }


def inspect() -> dict:
    index = fetch_page(SESSION_INDEX)
    voting = fetch_page(VOTING_PAGE)
    legacy = fetch_page(LEGACY_VOTING_PAGE)
    session_urls = []
    for item in index.get("session_links", []):
        match = re.search(r"(/sessao-plenaria/\d+/)", item["url"])
        if match:
            url = urljoin(BASE, match.group(1))
            if url not in session_urls:
                session_urls.append(url)
    details = [fetch_page(url) for url in session_urls[:5]]
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "scope": "diagnostic_only_no_telegram_no_repository_state_changes",
        "pages": {
            "session_index": index,
            "voting_tab": voting,
            "legacy_voting_route": legacy,
            "recent_session_details": details,
        },
    }


def main() -> int:
    report = inspect()
    output = Path("data/reports/plenario_probe.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    index = report["pages"]["session_index"]
    sessions = len(index.get("session_links", []))
    print(f"Sessões encontradas no índice: {sessions}")
    print(f"Detalhes consultados: {len(report['pages']['recent_session_details'])}")
    for key in ("voting_tab", "legacy_voting_route"):
        page = report["pages"][key]
        print(f"{key}: {page.get('http_status', page.get('status', 'unknown'))}; "
              f"URL final: {page.get('final_url', '-')}; links: {len(page.get('links', []))}")
    print(f"Relatório: {output}")
    return 0 if index.get("http_status") == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
