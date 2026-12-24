"""Mira (sin consumir nada) si hay respuestas 'malo' a un video en Telegram que todavía no se procesaron. Solo librería estándar: corre antes de instalar dependencias.
Imprime 'true' o 'false'."""
import json
import os
import re
import urllib.parse
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PALABRAS = re.compile(r"\b(malo|mala|mal|feo|fea|no me gust\w*|no sirve|no va|rehac\w*|rehaz\w*|reemplaz\w*|otro|error)\b", re.I)


def main():
    try:
        est = json.load(open(os.path.join(RAIZ, "data", "feedback.json")))
        if any(not m.get("hecho", True) for m in est.get("malos", [])):
            print("true")
            return
    except Exception:
        pass
    try:
        tok = os.environ["TELEGRAM_BOT_TOKEN"].strip()
        chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip() or open(os.path.join(RAIZ, "data", "chat_id.txt")).read().strip()
        try:
            offset = json.load(open(os.path.join(RAIZ, "data", "feedback.json"))).get("offset", 0)
        except Exception:
            offset = 0
        q = urllib.parse.urlencode({"offset": offset, "timeout": 0, "allowed_updates": json.dumps(["message"])})
        res = json.load(urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/getUpdates?{q}", timeout=30)).get("result", [])
        for u in res:
            m = u.get("message") or {}
            rep = m.get("reply_to_message")
            if str((m.get("chat") or {}).get("id")) == chat and rep and (rep.get("from") or {}).get("is_bot") and PALABRAS.search(m.get("text") or ""):
                print("true")
                return
    except Exception as e:
        print(f"! hay_malos: {e}", file=__import__("sys").stderr)
    print("false")


main()
