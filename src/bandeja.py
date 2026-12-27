"""Lector único de tus respuestas en Telegram (solo librería estándar).
Clasifica cada respuesta a un mensaje del bot: 'malo...' (rehacer) o 'ok/publicar' (aprobar para Instagram),
las guarda en data/feedback.json y data/aprobaciones.json y confirma el offset en Telegram."""
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(RAIZ, "data")
FEEDBACK = os.path.join(DATA, "feedback.json")
APROBACIONES = os.path.join(DATA, "aprobaciones.json")
ENVIADOS = os.path.join(DATA, "enviados.json")
MALO = re.compile(r"\b(malo|mala|mal|feo|fea|no me gust\w*|no sirve|no va|rehac\w*|rehaz\w*|reemplaz\w*|otro|error)\b", re.I)
APROBAR = re.compile(r"^\W*(ok|okey|okay|oka|listo|dale|va|bien|buenisimo|buenísimo|perfecto|aprobado|aprobar|apruebo|publicar|publica|publicalo|publicá|publícalo|subilo|subir|sube|si|sí)\b", re.I)


def _json(ruta, defecto):
    try:
        return json.load(open(ruta))
    except Exception:
        return defecto


def _guardar(ruta, datos):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    json.dump(datos, open(ruta, "w"), ensure_ascii=False, indent=1)


def _chat():
    c = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    return c or open(os.path.join(DATA, "chat_id.txt")).read().strip()


def telegram(metodo, **params):
    tok = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/{metodo}", data=urllib.parse.urlencode(params).encode())
    return json.load(urllib.request.urlopen(req, timeout=60))


def clasificar(texto):
    if MALO.search(texto or ""):
        return "malo"
    if APROBAR.search(texto or ""):
        return "aprobar"
    return None


def recibir():
    """Lee lo nuevo de Telegram, lo anota y confirma. Devuelve (malos_nuevos, aprobaciones_nuevas)."""
    est = _json(FEEDBACK, {"offset": 0, "malos": []})
    apro = _json(APROBACIONES, {"items": []})
    enviados = _json(ENVIADOS, {})
    res = telegram("getUpdates", offset=est.get("offset", 0), timeout=0, allowed_updates=json.dumps(["message"])).get("result", [])
    chat = _chat()
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    malos, aprobs, ultimo = [], [], est.get("offset", 0)
    for u in res:
        ultimo = max(ultimo, u["update_id"] + 1)
        m = u.get("message") or {}
        rep = m.get("reply_to_message")
        if str((m.get("chat") or {}).get("id")) != chat or not rep or not (rep.get("from") or {}).get("is_bot"):
            continue
        texto = (m.get("text") or "").strip()
        tipo = clasificar(texto)
        if not tipo:
            continue
        titulo = (rep.get("caption") or rep.get("text") or "").strip()[:200]
        origen = enviados.get(str(rep.get("message_id")))
        if not origen and titulo:
            origen = next((v for v in enviados.values() if v.get("titulo", "")[:60] == titulo[:60]), None)
        if tipo == "malo":
            n = {"titulo": titulo, "motivo": texto[:300], "fecha": ahora, "hecho": False}
            if origen:
                n["url"] = origen["url"]
            malos.append(n)
        else:
            a = {"titulo": (origen or {}).get("titulo", titulo), "fecha": ahora, "estado": "pendiente", "origen": origen}
            aprobs.append(a)
    est["offset"] = ultimo
    est["malos"] = (est.get("malos", []) + malos)[-100:]
    def _clave(x):
        o = x.get("origen") or {}
        return (o.get("url") or x.get("titulo"), o.get("run_id"), o.get("video"))      # otra versión (otra corrida) de la misma noticia SÍ se publica
    vistos = {_clave(i) for i in apro["items"] if i.get("estado") in ("pendiente", "publicando", "publicado")}
    nuevas = []
    for a in aprobs:
        clave = _clave(a)
        if clave not in vistos:
            vistos.add(clave)
            apro["items"].append(a)
            nuevas.append(a)
    aprobs = nuevas
    apro["items"] = apro["items"][-100:]
    _guardar(FEEDBACK, est)
    _guardar(APROBACIONES, apro)
    for n in malos:
        print(f"   video marcado como malo: {n['titulo'][:70]} | motivo: {n['motivo'][:80]}")
    for a in aprobs:
        print(f"   video aprobado para Instagram: {a['titulo'][:70]}")
    return malos, aprobs


def malos_pendientes():
    return [m for m in _json(FEEDBACK, {}).get("malos", []) if not m.get("hecho", True)]


def aprobaciones_pendientes():
    return [a for a in _json(APROBACIONES, {"items": []})["items"] if a.get("estado") == "pendiente"]


if __name__ == "__main__":
    recibir()
    print(f"pendientes: malos={len(malos_pendientes())} aprobaciones={len(aprobaciones_pendientes())}")
