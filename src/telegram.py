"""Envía los videos y los textos listos para publicar al Telegram del usuario."""
import os

import requests


def _api(metodo, **kw):
    tok = os.environ["TELEGRAM_BOT_TOKEN"]
    return requests.post(f"https://api.telegram.org/bot{tok}/{metodo}", timeout=300, **kw)


def enviar_video(ruta, titulo, descripcion, hashtags, fuente_url):
    chat = os.environ["TELEGRAM_CHAT_ID"]
    with open(ruta, "rb") as f:
        r = _api("sendVideo", data={"chat_id": chat, "supports_streaming": "true",
                                    "caption": titulo[:200]},
                 files={"video": f})
    if r.status_code != 200:
        print("   ! Telegram video:", r.status_code, r.text[:300])
        return False
    texto = (f"{titulo}\n\n{descripcion}\n\n{' '.join(hashtags)}\n\nFuente: {fuente_url}")
    _api("sendMessage", data={"chat_id": chat, "text": texto[:4000], "disable_web_page_preview": "true"})
    return True


def enviar_texto(txt):
    _api("sendMessage", data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": txt[:4000]})
