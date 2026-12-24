"""Videos que marcaste como malos: respondés al video en Telegram con 'malo' (y el motivo) y la próxima tanda hace uno de reemplazo."""
import json
import os
import re
from datetime import datetime, timezone

import telegram

RUTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "feedback.json")
PALABRAS = re.compile(r"\b(malo|mala|mal|feo|fea|no me gust\w*|no sirve|no va|rehac\w*|rehaz\w*|reemplaz\w*|otro|error)\b", re.I)


def _cargar():
    try:
        return json.load(open(RUTA))
    except Exception:
        return {"offset": 0, "malos": []}


def leer_malos():
    """Devuelve la lista de videos nuevos marcados como malos desde la última vez, y los anota en data/feedback.json."""
    est = _cargar()
    r = telegram._api("getUpdates", data={"offset": est.get("offset", 0), "timeout": 0, "allowed_updates": json.dumps(["message"])})
    res = r.json().get("result", []) if r.status_code == 200 else []
    chat = str(telegram.chat_id())
    try:
        enviados = json.load(open(os.path.join(os.path.dirname(RUTA), "enviados.json")))
    except Exception:
        enviados = {}
    nuevos, ultimo = [], est.get("offset", 0)
    for u in res:
        ultimo = max(ultimo, u["update_id"] + 1)
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) != chat:
            continue
        texto = m.get("text") or ""
        rep = m.get("reply_to_message")
        if not rep or not (rep.get("from") or {}).get("is_bot") or not PALABRAS.search(texto):
            continue
        titulo = (rep.get("caption") or rep.get("text") or "").strip()[:200]
        n = {"titulo": titulo, "motivo": texto.strip()[:300], "fecha": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")}
        origen = enviados.get(str(rep.get("message_id")))
        if not origen and titulo:                       # respaldo: por el título del video
            origen = next((v for v in enviados.values() if v.get("titulo", "")[:60] == titulo[:60]), None)
        if origen:
            n["url"] = origen["url"]                    # la nota de la que salió ese video: se rehace esa misma
        nuevos.append(n)
    est["offset"] = ultimo
    est["malos"] = (est.get("malos", []) + nuevos)[-100:]
    os.makedirs(os.path.dirname(RUTA), exist_ok=True)
    json.dump(est, open(RUTA, "w"), ensure_ascii=False, indent=1)
    for n in nuevos:
        print(f"   video marcado como malo: {n['titulo'][:70]} | motivo: {n['motivo'][:80]}")
    return nuevos
