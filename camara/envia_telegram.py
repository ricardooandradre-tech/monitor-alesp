#!/usr/bin/env python3
"""Envia um resumo diário específico ao Telegram, sem expor credenciais."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "data" / "camara" / "state" / "telegram_sent_dates.json"
MAX_MESSAGE_LENGTH = 3800


def _vote_block(vote: dict) -> str:
    lines = [
        str(vote.get("matter") or "Projeto sem identificação"),
        "Autor(es): " + (", ".join(vote.get("authors") or []) or "não identificado na fonte consultada"),
        "Resumo: " + (str(vote.get("summary") or "ementa não disponível")),
        "Resultado: " + str(vote.get("result") or "não informado"),
        "Tipo: " + ("nominal" if vote.get("vote_type") == "nominal" else "simbólica"),
    ]
    labels = (("A favor", "A favor"), ("Contra", "Contra"), ("Abstenções", "Abstenções"))
    counts = vote.get("counts") or {}
    for key, label in labels:
        item = counts.get(key) or {}
        count = item.get("count")
        names = item.get("names") or []
        if count is None:
            value = "não informado"
        else:
            value = str(count)
            if names:
                value += " — " + ", ".join(str(name) for name in names)
        lines.append(f"{label}: {value}")
    return "\n".join(lines)


def build_messages(digest: dict, day: str) -> list[str]:
    day_data = (digest.get("days") or {}).get(day)
    if not day_data:
        raise ValueError(f"O resumo não contém votações para {day}.")
    votes = day_data.get("votes") or []
    if not votes:
        raise ValueError(f"O resumo não contém projetos para {day}.")
    header = f"Câmara Municipal de São Paulo — votações de {day}"
    blocks = [_vote_block(vote) for vote in votes]
    chunks: list[list[str]] = []
    current: list[str] = []
    for block in blocks:
        proposed = "\n\n".join(current + [block])
        if len(header) + len(proposed) + 100 > MAX_MESSAGE_LENGTH and current:
            chunks.append(current)
            current = [block]
        else:
            current.append(block)
        if len(header) + len(block) + 100 > MAX_MESSAGE_LENGTH:
            raise ValueError("Um bloco de projeto excede o limite seguro do Telegram.")
    if current:
        chunks.append(current)
    total = len(chunks)
    return [
        f"{header} — parte {index}/{total}\n\n" + "\n\n".join(chunk)
        for index, chunk in enumerate(chunks, start=1)
    ]


def _load_state() -> dict:
    if not STATE.exists():
        return {"sent_dates": {}}
    return json.loads(STATE.read_text(encoding="utf-8"))


def _save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")


def send_messages(messages: list[str], day: str) -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("Secrets TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID precisam estar configurados.")

    payload_hash = hashlib.sha256("\\n\\n".join(messages).encode("utf-8")).hexdigest()
    state = _load_state()
    sent_dates = state.setdefault("sent_dates", {})
    progress = sent_dates.get(day) or {}
    if progress.get("status") == "sent":
        print(f"Envio de {day} já registrado; nenhuma mensagem repetida.")
        return 0
    if progress.get("sha256") and progress["sha256"] != payload_hash:
        raise RuntimeError("O resumo mudou durante um envio parcial; interrompido para evitar misturar versões.")

    already_sent = int(progress.get("sent_messages") or 0)
    if already_sent > len(messages):
        raise RuntimeError("O estado de envio excede a quantidade atual de mensagens.")

    for index in range(already_sent, len(messages)):
        message = messages[index]
        body = json.dumps({
            "chat_id": chat_id,
            "text": message,
            "disable_web_page_preview": True,
        }).encode("utf-8")
        request = Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(f"Falha ao enviar a parte {index + 1}/{len(messages)} ao Telegram (HTTP {exc.code}).") from None
        except (URLError, TimeoutError):
            raise RuntimeError(f"Falha de conexão ao enviar a parte {index + 1}/{len(messages)} ao Telegram.") from None
        if not result.get("ok"):
            raise RuntimeError(f"Telegram recusou a parte {index + 1}/{len(messages)}: {result.get('description', 'erro sem descrição')}")

        sent_dates[day] = {
            "status": "sending",
            "sent_messages": index + 1,
            "messages": len(messages),
            "sha256": payload_hash,
        }
        _save_state(state)

    sent_dates[day] = {
        "status": "sent",
        "sent_messages": len(messages),
        "sent_at": datetime.now(timezone.utc).isoformat(),
        "messages": len(messages),
        "sha256": payload_hash,
    }
    _save_state(state)
    print(json.dumps({"telegram_sent": True, "date": day, "messages": len(messages)}, ensure_ascii=False))
    return len(messages)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--digest", required=True, type=Path)
    parser.add_argument("--date", required=True)
    args = parser.parse_args()
    digest = json.loads(args.digest.read_text(encoding="utf-8"))
    messages = build_messages(digest, args.date)
    send_messages(messages, args.date)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
