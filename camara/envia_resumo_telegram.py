#!/usr/bin/env python3
"""Envia uma edição arquivada do resumo da Câmara ao Telegram, uma única vez."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "data/camara/telegram_dispatch_2026-12-16.json"
STATE = ROOT / "data/camara/state/telegram_dispatch_sent.json"
LIMIT = 3400


def _party_line(label: str, item: dict) -> str:
    parties = item.get("parties") or {}
    if parties:
        value = ", ".join(f"{party}: {count}" for party, count in parties.items())
    elif item.get("count") is not None:
        value = f"siglas não disponíveis na fonte ({item['count']} votos)"
    else:
        value = "não informado"
    return f"{label}: {value}"


def format_vote(vote: dict) -> str:
    lines = [
        f"{vote.get('matter', 'Matéria')}",
        f"Autor(es): {', '.join(vote.get('authors') or []) or 'não identificado'}",
        f"Resumo: {vote.get('summary') or 'ementa não disponível'}",
        f"Resultado: {vote.get('result') or 'não informado'}",
    ]
    if vote.get("vote_type") == "nominal":
        for label in ("A favor", "Contra", "Abstenções"):
            item = (vote.get("counts") or {}).get(label) or {}
            lines.append(_party_line(label, item))
            if item.get("has_discrepancy"):
                lines.append(
                    f"Conferência: votos detalhados={item.get('count')}; "
                    f"placar agregado oficial={item.get('official_count')}."
                )
    else:
        lines.append("Votação: simbólica; sem divisão nominal por partido.")
    return "\n".join(lines)


def split_block(block: str, max_chars: int) -> list[str]:
    """Divide uma matéria longa sem descartar texto."""
    pieces = []
    remaining = block
    while len(remaining) > max_chars:
        cut = remaining.rfind("\n", 0, max_chars + 1)
        if cut <= 0:
            cut = max_chars
        pieces.append(remaining[:cut])
        remaining = remaining[cut:].lstrip("\n")
    if remaining:
        pieces.append(remaining)
    return pieces


def build_messages(digest: dict, day: str, limit: int = LIMIT) -> list[str]:
    votes = (digest.get("days") or {}).get(day, {}).get("votes", [])
    header = f"Votações de projetos — Câmara Municipal de São Paulo\nData: {day}\n"
    if limit <= len(header) + 80:
        raise ValueError("Limite de mensagem insuficiente para o cabeçalho.")
    messages: list[str] = []
    current = header
    for vote in votes:
        matter = vote.get("matter", "Matéria")
        pieces = split_block(format_vote(vote), limit - len(header) - 80)
        for index, piece in enumerate(pieces):
            label = piece if index == 0 else f"{matter} (continuação)\n{piece}"
            candidate = current + "\n" + label + "\n"
            if len(candidate) > limit and current != header:
                messages.append(current.rstrip())
                current = header
                candidate = current + "\n" + label + "\n"
            if len(candidate) > limit:
                raise ValueError(f"Não foi possível dividir a matéria dentro do limite: {matter}")
            current = candidate
    if current != header:
        messages.append(current.rstrip())
    return messages


def send_message(token: str, chat_id: str, text: str) -> dict:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = urlencode({"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"}).encode()
    request = Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError("Telegram recusou uma das mensagens.")
    return result


def main() -> int:
    input_path = Path(os.environ.get("TELEGRAM_DIGEST_FILE", str(DEFAULT_INPUT)))
    digest = json.loads(input_path.read_text(encoding="utf-8"))
    day = os.environ.get("TELEGRAM_DIGEST_DATE", "2026-12-16")
    messages = build_messages(digest, day)
    if not messages:
        raise SystemExit(f"Nenhuma votação encontrada para {day}.")

    digest_hash = hashlib.sha256(input_path.read_bytes()).hexdigest()
    STATE.parent.mkdir(parents=True, exist_ok=True)
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if digest_hash in state.get("sent_digests", []):
        print(f"Resumo de {day} já enviado anteriormente; nenhum reenvio realizado.")
        return 0

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        raise SystemExit("Secrets TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID não configurados.")

    for index, message in enumerate(messages, start=1):
        send_message(token, chat_id, f"({index}/{len(messages)})\n{message}")
        print(f"Mensagem {index}/{len(messages)} aceita pela API do Telegram.")

    sent = state.setdefault("sent_digests", [])
    sent.append(digest_hash)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Envio concluído: {len(messages)} mensagens para {day}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
