"""Envía los videos y los textos listos para publicar al Telegram del usuario."""
import os

import requests


_CHAT = None


def chat_id():
    """Usa TELEGRAM_CHAT_ID si existe; si no, lo averigua solo del último mensaje que le escribiste al bot."""
    global _CHAT
    if _CHAT:
        return _CHAT
    c = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    guardado = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "chat_id.txt")
    if not c and os.path.exists(guardado):
        c = open(guardado).read().strip()
    if not c:
        r = _api("getUpdates")
        datos = r.json()
        print(f"   getUpdates -> ok={datos.get('ok')} mensajes={len(datos.get('result', []))} {datos.get('description', '')}")
        for u in reversed(datos.get("result", [])):
            m = u.get("message") or u.get("channel_post") or {}
            if m.get("chat", {}).get("id"):
                c = str(m["chat"]["id"])
                break
        if not c:
            raise RuntimeError("No encuentro tu chat: abre tu bot en Telegram y escríbele 'hola'.")
        print("   chat id encontrado automáticamente")
        try:
            open(guardado, "w").write(c)
        except Exception:
            pass
    _CHAT = c
    return c


def _api(metodo, **kw):
    tok = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    return requests.post(f"https://api.telegram.org/bot{tok}/{metodo}", timeout=300, **kw)


def enviar_video(ruta, titulo, descripcion, hashtags, fuente_url):
    chat = chat_id()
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
    _api("sendMessage", data={"chat_id": chat_id(), "text": txt[:4000]})


def verificar():
    """Comprueba que el token sirva. Devuelve el nombre del bot o lanza error claro."""
    r = _api("getMe")
    d = r.json()
    if not d.get("ok"):
        raise RuntimeError(f"El TELEGRAM_BOT_TOKEN no es válido ({d.get('description')}). Revisa el secreto en GitHub.")
    print("   bot de Telegram:", d["result"].get("username"))
    return d["result"].get("username")
