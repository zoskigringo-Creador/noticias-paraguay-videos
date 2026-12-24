"""Envía los videos y los textos listos para publicar al Telegram del usuario."""
import json
import os
import time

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
        res = datos.get("result", [])
        print(f"   getUpdates -> ok={datos.get('ok')} eventos={len(res)} {datos.get('description', '')}")
        chats = []  # (chat_id, tipo)
        for u in res:
            for clave in ("message", "channel_post", "my_chat_member", "edited_message"):
                ch = (u.get(clave) or {}).get("chat")
                if ch and ch.get("id") is not None:
                    chats.append((str(ch["id"]), ch.get("type", "private")))
        # preferir grupos / canales sobre el chat privado
        grupos = [x for x in chats if x[1] in ("group", "supergroup", "channel")]
        elegido = (grupos or chats)
        if elegido:
            c = elegido[-1][0]
            print(f"   chat encontrado ({elegido[-1][1]})")
        if not c:
            raise RuntimeError("No encuentro el chat: agrega el bot al grupo, hazlo administrador y escribe un mensaje en el grupo.")
        try:
            open(guardado, "w").write(c)
        except Exception:
            pass
    _CHAT = c
    return c


ENVIADOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "enviados.json")
_CTX = {}      # nota del video que se está enviando: url y título


def _registrar(r):
    """Anota qué nota corresponde a cada mensaje enviado, para que un 'malo' sobre CUALQUIER mensaje del video rehaga esa misma nota."""
    try:
        if r is None or r.status_code != 200 or not _CTX.get("url"):
            return
        mid = str(r.json()["result"]["message_id"])
        try:
            d = json.load(open(ENVIADOS))
        except Exception:
            d = {}
        d[mid] = {k: v for k, v in _CTX.items() if v}
        for k in list(d)[:-400]:
            d.pop(k, None)
        json.dump(d, open(ENVIADOS, "w"), ensure_ascii=False)
    except Exception:
        pass


def _api(metodo, **kw):
    tok = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    return requests.post(f"https://api.telegram.org/bot{tok}/{metodo}", timeout=300, **kw)


def _api_texto(metodo, intentos=4, **kw):
    """Mensajes de texto: si la conexión se corta se reintenta (no cuesta nada repetir un texto). Nunca tumba el video."""
    for i in range(intentos):
        try:
            r = _api(metodo, **kw)
            if r.status_code == 200:
                return r
            if r.status_code == 429:
                time.sleep(int(r.json().get("parameters", {}).get("retry_after", 5)) + 1)
                continue
        except Exception as e:
            print(f"   ! Telegram ({metodo}) intento {i + 1}: {type(e).__name__}")
        time.sleep(3 * (i + 1))
    print(f"   ! Telegram ({metodo}): no pude enviar este mensaje; sigo")
    return None


def _medidas(ruta):
    import subprocess
    try:
        o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                            "-of", "default=nw=1:nk=1", ruta], capture_output=True, text=True).stdout.split()
        return int(o[0]), int(o[1]), int(float(o[2]))
    except Exception:
        return 1080, 1920, 0


def _documento(ruta, leyenda, intentos=4):
    """Envía un archivo como documento (sin recompresión). Reintenta si Telegram corta y deja constancia en el log."""
    for i in range(intentos):
        try:
            with open(ruta, "rb") as f:
                r = _api("sendDocument", data={"chat_id": chat_id(), "caption": leyenda},
                         files={"document": (os.path.basename(ruta), f)})
            if r.status_code == 200:
                _registrar(r)
                print(f"   Telegram recibió archivo {os.path.basename(ruta)} ({os.path.getsize(ruta) / 1e6:.1f} MB)")
                return True
            if r.status_code == 429:
                time.sleep(int(r.json().get("parameters", {}).get("retry_after", 5)) + 1)
                continue
            print(f"   ! Telegram archivo {os.path.basename(ruta)}: {r.status_code} {r.text[:150]}")
        except Exception as e:
            print(f"   ! Telegram archivo {os.path.basename(ruta)} intento {i + 1}: {type(e).__name__}")
        time.sleep(3 * (i + 1))
    print(f"   ! no pude enviar {os.path.basename(ruta)}")
    return False


def enviar_video(ruta, titulo, descripcion, hashtags, fuente_url, motivo="", portada=None, texto_tiktok="", texto_instagram=""):
    chat = chat_id()
    ig_texto = texto_instagram or f"{descripcion}\n\n{' '.join(hashtags)}"
    _CTX.clear()
    _CTX.update({"url": fuente_url, "titulo": titulo[:200], "run_id": os.environ.get("GITHUB_RUN_ID", ""),
                 "video": os.path.basename(ruta), "portada": os.path.basename(portada) if portada else "", "ig": ig_texto[:2200]})
    ancho, alto, dur = _medidas(ruta)
    r = None
    for intento in range(1, 4):                     # la subida a veces se corta por la red: se reintenta
        try:
            with open(ruta, "rb") as f:
                r = _api("sendVideo", data={"chat_id": chat, "supports_streaming": "true", "caption": titulo[:200],
                                            "width": ancho, "height": alto, "duration": dur},
                         files={"video": f})
            break
        except requests.exceptions.RequestException as e:
            print(f"   ! la subida del video a Telegram se cortó (intento {intento}/3): {type(e).__name__}")
            if intento == 3:
                return False
            time.sleep(8 * intento)
    if r.status_code != 200:
        print("   ! Telegram video:", r.status_code, r.text[:300])
        return False
    _registrar(r)
    try:
        v = r.json()["result"].get("video", {})
        print(f"   Telegram recibió video {v.get('width')}x{v.get('height')} {os.path.getsize(ruta) / 1e6:.1f} MB")
    except Exception:
        pass
    if portada and os.path.exists(portada):   # portada lista para subir (como archivo: sin recompresión)
        _documento(portada, "Portada 1080x1920 para este video")
    _documento(ruta, "Archivo original Full HD 1080x1920 (el que tenés que subir a TikTok/Reels)")
    tt = texto_tiktok or f"{descripcion}\n{' '.join(hashtags[:5])}"
    ig = texto_instagram or f"{descripcion}\n\n{' '.join(hashtags)}"
    _registrar(_api_texto("sendMessage", data={"chat_id": chat, "text": ("TIKTOK (copiar y pegar):\n\n" + tt)[:4000]}))
    _registrar(_api_texto("sendMessage", data={"chat_id": chat, "text": ("INSTAGRAM (copiar y pegar):\n\n" + ig)[:4000]}))
    radar = f"\n\nRadar: {motivo}" if motivo else ""
    texto = f"(Solo para vos, NO publicar) Nota original: {fuente_url}{radar}"
    _registrar(_api_texto("sendMessage", data={"chat_id": chat, "text": texto[:4000], "disable_web_page_preview": "true"}))
    return True


def enviar_texto(txt):
    _api_texto("sendMessage", data={"chat_id": chat_id(), "text": txt[:4000]})


def verificar():
    """Comprueba que el token sirva. Devuelve el nombre del bot o lanza error claro."""
    r = _api("getMe")
    d = r.json()
    if not d.get("ok"):
        raise RuntimeError(f"El TELEGRAM_BOT_TOKEN no es válido ({d.get('description')}). Revisa el secreto en GitHub.")
    print("   bot de Telegram:", d["result"].get("username"))
    return d["result"].get("username")
