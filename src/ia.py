"""Gemini (gratis): elige las noticias y escribe los guiones."""
import json
import os
import random
import re
import time

import requests

from config import GEMINI_MODEL, MIN_FUTBOL_PROPORCION


_MODELOS = []   # modelos a probar, en orden
_MALOS = set()


def _descubrir_modelos(key):
    """Pregunta a Google qué modelos 'flash' puede usar esta clave."""
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                         params={"key": key, "pageSize": 200}, timeout=30)
        nombres = [m["name"].split("/")[-1] for m in r.json().get("models", [])
                   if "generateContent" in m.get("supportedGenerationMethods", [])]
    except Exception as e:
        print("   ! no pude listar modelos:", e)
        return []
    flash = [n for n in nombres if "flash" in n and not any(x in n for x in ("image", "tts", "live", "audio", "preview-", "exp", "thinking", "robotics", "computer"))]
    # primero los 'lite' y más nuevos (orden alfabético inverso aproxima versión más nueva)
    flash.sort(key=lambda n: ("lite" not in n, n), reverse=False)
    print("   modelos disponibles:", flash[:8])
    return flash


def _gemini(prompt, json_mode=True, reintentos=4):
    key = os.environ["GEMINI_API_KEY"].strip()
    if not _MODELOS:
        if os.getenv("GEMINI_MODEL"):
            _MODELOS.append(os.getenv("GEMINI_MODEL"))
        _MODELOS.extend(["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-flash-lite-latest", "gemini-flash-latest"])
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.9}}
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    descubierto = False
    while True:
        modelos = [m for m in _MODELOS if m not in _MALOS]
        if not modelos:
            if descubierto:
                raise RuntimeError("Gemini: ningún modelo disponible para esta clave")
            descubierto = True
            _MODELOS.extend(m for m in _descubrir_modelos(key) if m not in _MODELOS)
            continue
        modelo = modelos[0]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
        for i in range(reintentos):
            r = requests.post(url, params={"key": key}, json=body, timeout=90)
            if r.status_code == 200:
                try:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    return json.loads(txt) if json_mode else txt
                except Exception as e:
                    print("   ! respuesta Gemini rara:", e, r.text[:300])
                    time.sleep(3)
                    continue
            if r.status_code in (404, 400) and ("no longer available" in r.text or "not found" in r.text.lower() or r.status_code == 404):
                print(f"   ! modelo {modelo} no sirve ({r.status_code}), pruebo otro")
                _MALOS.add(modelo)
                break
            if r.status_code in (429, 500, 503):
                espera = 15 * (i + 1)
                print(f"   ! Gemini {modelo} {r.status_code}, espero {espera}s: {r.text[:120]}")
                time.sleep(espera)
                continue
            print("   ! Gemini error", r.status_code, r.text[:300])
            time.sleep(4)
        else:
            raise RuntimeError(f"Gemini no respondió con {modelo}")
        # si salimos por 'break' (modelo malo) el while prueba el siguiente


def elegir(noticias, tendencias, cantidad):
    """Devuelve las `cantidad` noticias a convertir en video (con cupo de fútbol)."""
    min_fut = max(1, round(cantidad * MIN_FUTBOL_PROPORCION))
    lista = noticias[:90]
    texto = "\n".join(f"{i}. [{n['fuente']}]{' [FUTBOL]' if n['futbol'] else ''} {n['titulo']}" for i, n in enumerate(lista))
    prompt = f"""Eres editor de un canal de noticias de Paraguay para TikTok/Reels.
Elige las {cantidad} noticias con más potencial de interés para el público paraguayo hoy.
Reglas:
- Al menos {min_fut} deben ser de fútbol (las marcadas [FUTBOL]) si hay suficientes.
- Prioriza lo que la gente consume y comenta: temas en tendencia, lo que afecta el bolsillo y la vida diaria (precios, servicios, clima, economía), deportes y temas virales.
- Si varias fuentes hablan de lo mismo, es una noticia fuerte: elige una sola vez.
- Evita tragedias graves con víctimas, contenido morbo o muy sensible; evita duplicados.
Tendencias de búsqueda hoy en Paraguay (pista): {', '.join(tendencias[:20]) or 'sin datos'}

Noticias:
{texto}

Responde SOLO JSON: {{"elegidas": [numeros de las noticias, en orden de importancia]}}"""
    try:
        res = _gemini(prompt)["elegidas"]
        idx = []
        for x in res:
            if isinstance(x, int) and 0 <= x < len(lista) and x not in idx:
                idx.append(x)
        elegidas = [lista[i] for i in idx][:cantidad]
        if len(elegidas) >= max(2, cantidad // 2):
            return elegidas
    except Exception as e:
        print("   ! elegir falló, uso método simple:", e)
    # Plan B simple: fútbol primero según cupo, luego repartir por fuente
    fut = [n for n in lista if n["futbol"]][:min_fut]
    resto, vistos = [], {n["url"] for n in fut}
    por_fuente = {}
    for n in lista:
        if n["url"] not in vistos and not n["futbol"]:
            por_fuente.setdefault(n["fuente"], []).append(n)
    while len(fut) + len(resto) < cantidad and any(por_fuente.values()):
        for k in list(por_fuente):
            if por_fuente[k] and len(fut) + len(resto) < cantidad:
                resto.append(por_fuente[k].pop(0))
    return fut + resto


def guion(noticia, contexto, tanda, es_futbol):
    saludo = {"manana": "Es la tanda de la mañana (puedes abrir con un saludo breve de buenos días)",
              "tarde": "Es la tanda de la tarde",
              "noche": "Es la tanda de la noche (cierra con tono de resumen del día)"}.get(tanda, "")
    prompt = f"""Eres guionista de videos verticales de noticias de Paraguay (TikTok, Reels, Shorts). {saludo}.
Escribe el guion de UN video de unos 55 segundos (entre 125 y 145 palabras) sobre esta noticia.

TITULAR: {noticia['titulo']}
FUENTE: {noticia['fuente']}
TEXTO DE REFERENCIA (úsalo solo para entender los hechos):
{contexto or '(sin texto; básate solo en el titular y no inventes datos)'}

Reglas OBLIGATORIAS:
- Reescribe con tus propias palabras. NO copies frases del texto original.
- Primera frase: un gancho fuerte que haga seguir viendo (pregunta o dato llamativo).
- Español claro, ritmo ágil, entretenido, cercano; puedes usar un toque de voseo paraguayo ("vos", "tenés") sin exagerar. Frases cortas.
- Menciona la fuente UNA vez de forma natural ("según {noticia['fuente']}").
- Usa solo hechos del texto/titular. Nada de inventar cifras, nombres ni declaraciones.
- Personas o empresas investigadas: usa "según reportes", "presuntamente"; no acuses ni insultes.
- Sin humor sobre tragedias. Nada de emojis ni hashtags dentro del guion.
- Termina con un cierre breve invitando a seguir el canal o a comentar.
{"- Es de FÚTBOL: tono de relator entusiasta pero respetuoso." if es_futbol else ""}
- Números y siglas escritos para ser leídos en voz alta (ej. "diecinueve millones de dólares", "A N D E" -> "la ANDE").

También devuelve:
- "titulo": título corto y llamativo (máx 70 caracteres), sin comillas.
- "imagenes": 6 búsquedas en INGLÉS de 2-4 palabras para fotos de stock que ilustren el tema de forma genérica (sin nombres de personas ni marcas). Ej: "power outage city night", "soccer stadium crowd".
- "hashtags": 7 hashtags (con #), mezcla de #Paraguay y del tema.
- "descripcion": 1-2 frases para el pie del post.

Responde SOLO JSON con las claves: titulo, guion, imagenes, hashtags, descripcion."""
    d = _gemini(prompt)
    d["guion"] = re.sub(r"\s+", " ", d["guion"]).strip()
    return d
