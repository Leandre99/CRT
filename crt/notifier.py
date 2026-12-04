"""Envoi Telegram : texte seul, ou photo (graphique du signal) avec légende."""
from __future__ import annotations

import json
import logging
import uuid
import urllib.request
from pathlib import Path

log = logging.getLogger("crt.notifier")


def _envoyer(req: urllib.request.Request, jeton: str) -> bool:
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status == 200
    except Exception as e:  # noqa: BLE001
        log.error("Telegram : message non envoyé (%s)", str(e).replace(jeton, "***"))
        return False


def texte(cfg: dict, message: str) -> bool:
    jeton, chat = cfg.get("telegram_token"), cfg.get("telegram_chat_id")
    if not (jeton and chat):
        log.info("(Telegram non configuré)\n%s", message)
        return False
    corps = json.dumps({"chat_id": chat, "text": message}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{jeton}/sendMessage", data=corps,
                                 headers={"Content-Type": "application/json"}, method="POST")
    return _envoyer(req, jeton)


def photo(cfg: dict, fichier: Path, legende: str) -> bool:
    jeton, chat = cfg.get("telegram_token"), cfg.get("telegram_chat_id")
    if not (jeton and chat):
        log.info("(Telegram non configuré) %s\n%s", fichier, legende)
        return False
    b = uuid.uuid4().hex
    parties = []
    for nom, val in (("chat_id", str(chat)), ("caption", legende[:1024])):
        parties.append(f'--{b}\r\nContent-Disposition: form-data; name="{nom}"\r\n\r\n{val}\r\n'.encode())
    parties.append(f'--{b}\r\nContent-Disposition: form-data; name="photo"; filename="{Path(fichier).name}"\r\n'
                   f"Content-Type: image/png\r\n\r\n".encode() + Path(fichier).read_bytes() + b"\r\n")
    parties.append(f"--{b}--\r\n".encode())
    req = urllib.request.Request(f"https://api.telegram.org/bot{jeton}/sendPhoto", data=b"".join(parties),
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"}, method="POST")
    return _envoyer(req, jeton) or texte(cfg, legende)          # si la photo échoue, au moins le texte
