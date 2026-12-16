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


_MEDIOS = ["ABC Color", "ABC", "Última Hora", "Ultima Hora", "Telefuturo", "La Nación", "La Nacion", "Hoy", "NPY", "Unicanal",
           "ultimahora.com", "abc.com.py", "telefuturo.com.py", "lanacion.com.py", "D10", "Noticias Paraguay"]


def _tiene_medio(txt):
    return any(re.search(r"(?<!\w)" + re.escape(m) + r"(?!\w)", txt, flags=re.I) for m in _MEDIOS)


def _sin_medios(txt, por_frases=True):
    """Quita menciones a diarios/canales. En el guion elimina la frase entera para no dejarla rota."""
    if not _tiene_medio(txt):
        return txt
    if por_frases:
        frases = re.split(r"(?<=[.!?])\s+", txt)
        buenas = [f for f in frases if not _tiene_medio(f)]
        if len(buenas) >= 5:
            return " ".join(buenas)
    for m in sorted(_MEDIOS, key=len, reverse=True):
        txt = re.sub(r"(?<!\w)" + re.escape(m) + r"(?!\w)", "", txt, flags=re.I)
    txt = re.sub(r"\b(según|segun)\s*([,.;])", r"\2", txt, flags=re.I)
    return re.sub(r"\s{2,}", " ", re.sub(r"\s+([,.;:!?])", r"\1", txt)).strip()


def guion(noticia, contexto, tanda, es_futbol):
    saludo = {"manana": "Es la tanda de la mañana (podés abrir con un 'buen día' breve, pero el gancho va primero)",
              "tarde": "Es la tanda de la tarde",
              "noche": "Es la tanda de la noche (podés cerrar con tono de 'lo que dejó el día')"}.get(tanda, "")
    prompt = f"""Sos guionista estrella de videos verticales de noticias para el público de Paraguay (TikTok, Reels, Shorts). {saludo}.
Escribí el guion de UN video de unos 50 segundos (entre 115 y 135 palabras) sobre esta noticia. Se lo va a leer una voz en off, así que tiene que sonar a una persona CONTANDO ALGO A UN AMIGO, no a un locutor leyendo un diario.

TITULAR (solo referencia, no lo copies): {noticia['titulo']}
TEXTO DE REFERENCIA (usalo solo para entender los hechos):
{contexto or '(sin texto; basate solo en el titular y no inventes datos)'}

ESTRUCTURA (obligatoria):
1. GANCHO (máx. 12 palabras): una pregunta, un dato que sorprende o algo que toca el bolsillo/la vida diaria. Nada de "Hola", "Atención" ni "Última hora".
2. QUÉ PASÓ: lo central en 2-3 frases cortas, con el dato más fuerte.
3. POR QUÉ TE IMPORTA: qué cambia para la gente, para el hincha, para el bolsillo. Esto es lo que engancha.
4. UN DETALLE que casi nadie nota o un giro (solo si sale del texto).
5. CIERRE: una pregunta directa para que comenten ("¿Y vos qué pensás?", "¿Te afecta?", "¿Quién gana el clásico?") + invitación corta a seguir el canal.

ESTILO:
- Español paraguayo natural y cercano; voseo ("vos", "tenés", "mirá", "fijate") sin exagerar, sin lunfardo argentino.
- Frases MUY cortas (6-14 palabras). Mezclá frases cortas con alguna un poco más larga para dar ritmo. Usá comas y puntos para marcar las pausas.
- Palabras de todos los días. Cero lenguaje de comunicado oficial ni de diario ("se informó", "cabe destacar", "en ese contexto").
- Podés usar expresiones suaves como "ojo", "y acá viene lo bueno", "ahora bien", pero no más de dos.
{"- Es de FÚTBOL: tono de relator apasionado pero respetuoso, con emoción en los goles, resultados y polémicas." if es_futbol else ""}

REGLAS OBLIGATORIAS:
- NO nombres ningún diario, canal, portal, sitio web ni medio de prensa. Jamás digas "según ...", "informó ..." seguido de un medio. Contá los hechos como propios, con tus palabras. (Sí podés nombrar instituciones, empresas, clubes y personas que aparecen en la noticia.)
- Reescribí con tus palabras; no copies frases del texto original.
- Usá solo hechos del texto o del titular. No inventes cifras, nombres ni declaraciones.
- Si hay personas o empresas investigadas: "según reportes", "presuntamente"; no acuses ni insultes.
- Sin humor con tragedias. Sin emojis ni hashtags dentro del guion.
- Números y siglas para leer en voz alta ("diecinueve millones de dólares", "la ANDE").

También devolvé:
- "titulo": título corto, fuerte y curioso (máx 60 caracteres), sin comillas, sin nombrar medios.
- "imagenes": 6 búsquedas en INGLÉS de 2-4 palabras para fotos de stock genéricas de respaldo (sin nombres de personas ni marcas).
- "hashtags": 7 hashtags (con #), mezcla de #Paraguay y del tema.
- "descripcion": 1-2 frases para el pie del post, con una pregunta; sin nombrar medios.

Respondé SOLO JSON con las claves: titulo, guion, imagenes, hashtags, descripcion."""
    d = _gemini(prompt)
    d["guion"] = _sin_medios(re.sub(r"\s+", " ", d["guion"]).strip())
    d["titulo"] = _sin_medios(d.get("titulo", noticia["titulo"]), False)[:70]
    d["descripcion"] = _sin_medios(d.get("descripcion", ""), False)
    return d
