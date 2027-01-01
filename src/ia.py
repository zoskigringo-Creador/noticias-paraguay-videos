"""Gemini (gratis): elige las noticias y escribe los guiones."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo
import os
import random
import re
import unicodedata
import time

import requests

from config import GEMINI_MODEL, MIN_FUTBOL_PROPORCION


_MODELOS = []   # modelos a probar, en orden
_MALOS = set()
ROIS = {}
CAJAS = {}      # ruta -> [x0,y0,x1,y1] (0-1): todo lo que NO se puede cortar al encuadrar (cabezas completas, brazos, objetos en mano)         # ruta de foto -> hasta 2 regiones de detalle [x0,y0,x1,y1] (0-1) para armar otros planos
SUJETO_OK = set()  # fotos que la visión juzgó compatibles con el protagonista de la noticia
FOCOS = {}        # ruta de foto -> posición horizontal del sujeto (0-1), según la visión
_TEMP = set()      # modelos saturados (503/429) que se descansan un rato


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
    partes = prompt if isinstance(prompt, list) else [{"text": prompt}]
    body = {"contents": [{"parts": partes}],
            "generationConfig": {"temperature": 0.9}}
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    descubierto = False
    vueltas = 0
    while True:
        modelos = [m for m in _MODELOS if m not in _MALOS and m not in _TEMP]
        if not modelos and _TEMP and vueltas < 3:
            vueltas += 1
            print("   ! todos los modelos saturados, espero 30s y reintento")
            time.sleep(30)
            _TEMP.clear()
            continue
        if not modelos:
            if descubierto:
                raise RuntimeError("Gemini: ningún modelo disponible para esta clave")
            descubierto = True
            _MODELOS.extend(m for m in _descubrir_modelos(key) if m not in _MODELOS)
            continue
        modelo = modelos[0]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
        for i in range(reintentos):
            try:
                r = requests.post(url, params={"key": key}, json=body, timeout=(15, 60))
            except requests.exceptions.RequestException as e:
                # Gemini colgado o conexión cortada: no tumba el video, se prueba otro modelo (o se reintenta)
                print(f"   ! Gemini {modelo} sin respuesta ({type(e).__name__}), intento {i + 1}")
                if len([m for m in _MODELOS if m not in _MALOS]) > 1:
                    _TEMP.add(modelo)
                    break
                time.sleep(5 * (i + 1))
                continue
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
                if i >= 1 and len([m for m in _MODELOS if m not in _MALOS]) > 1:
                    print(f"   ! Gemini {modelo} saturado ({r.status_code}), pruebo otro modelo")
                    _TEMP.add(modelo)
                    break
                espera = 10 * (i + 1)
                print(f"   ! Gemini {modelo} {r.status_code}, espero {espera}s: {r.text[:100]}")
                time.sleep(espera)
                continue
            print("   ! Gemini error", r.status_code, r.text[:300])
            time.sleep(4)
        else:
            raise RuntimeError(f"Gemini no respondió con {modelo}")
        # si salimos por 'break' (modelo malo) el while prueba el siguiente


PERFIL_CONSUMO = """Qué consume el público paraguayo (según Google Trends/Year in Search 2026, búsquedas y redes):
- EL CLIMA es lo que más se busca: 'tiempo', 'clima', 'tiempo mañana' (calor extremo, tormentas, alertas, frío).
- FÚTBOL es pasión de multitudes: Olimpia y Cerro Porteño (top 10 de búsquedas), la Albirroja y el Mundial, clásicos, fichajes, polémicas arbitrales.
- Lo que toca el bolsillo y la vida diaria: ANDE/cortes de luz, agua, combustibles, dólar, precios de la canasta, salarios, IPS, impuestos, tarifas, remesas.
- WhatsApp, Facebook, Instagram y la IA son de lo más usado/buscado: tecnología cotidiana, estafas y fraudes digitales, nuevas reglas de redes para menores.
- Curiosidades, virales, farándula local, orgullo nacional ('Paraguay hizo historia'), historias humanas.
- Emergencias en curso (temporal, crecida, alertas) y buenas noticias con gente real (solidaridad, ayuda, orgullo paraguayo) son lo que más seguidores nos trajo.
- Política y seguridad interesan, pero con tono respetuoso y solo cuando afectan a la gente (nada de morbo)."""


def _intercalar(noticias, maximo):
    """Reparte por turnos entre diarios para que los primeros de la lista no se coman el cupo."""
    por = {}
    for n in noticias:
        por.setdefault(n["fuente"], []).append(n)
    out = []
    while len(out) < maximo and any(por.values()):
        for k in list(por):
            if por[k] and len(out) < maximo:
                out.append(por[k].pop(0))
    return out


def _hace(n):
    f = n.get("fecha")
    if not f:
        return ""
    h = (datetime.now(ZoneInfo("UTC")) - f).total_seconds() / 3600
    return f" [hace {max(0, round(h))}h]"


RELEVANCIA_MIN = 6.0


def elegir(noticias, tendencias, cantidad, mas_leidas=None, ya_enviadas=None):
    """Radar de consumo: elige las `cantidad` noticias con más potencial según lo que el país consume hoy."""
    min_fut = max(1, round(cantidad * MIN_FUTBOL_PROPORCION))
    min_pos = max(2, round(cantidad * 0.4))        # al menos 2 historias positivas por tanda (de 5: 2)
    max_fut = max(1, min(2, cantidad // 3 + 1))     # fútbol: tope de 2 por tanda
    leidas = set(mas_leidas or [])
    lista = _intercalar(noticias, 150)
    extra = os.environ.get("INDICACIONES", "").strip()
    extra = ("\n- INDICACIÓN DEL EDITOR PARA ESTA TANDA (prioridad máxima, por encima de lo demás): " + extra) if extra else ""
    ya_txt = ("\nYa enviado hoy:\n" + "\n".join("- " + t for t in ya_enviadas[-14:])) if ya_enviadas else ""
    texto = "\n".join(f"{i}. [{n['fuente']}]{' [FUTBOL]' if n['futbol'] else ''}{' [MAS LEIDA]' if n['url'].split('?')[0] in leidas else ''}{_hace(n)} {n['titulo']}"
                      for i, n in enumerate(lista))
    prompt = f"""Sos analista de audiencia y editor de un canal de noticias de Paraguay para TikTok/Reels/Shorts.
Tu trabajo: elegir las {cantidad} noticias de hoy con MÁS potencial de ser vistas, compartidas y comentadas en Paraguay.

{PERFIL_CONSUMO}

Pistas de HOY:
- Búsquedas en tendencia en Paraguay (Google Trends, con volumen): {', '.join(tendencias[:20]) or 'sin datos'}
- FRESCURA: cada nota trae [hace Nh]. Queremos PAN CALIENTE: priorizá lo publicado en las últimas 6 horas y lo que sea "último momento"; una nota de más de 18 horas solo entra si es muy fuerte y sigue vigente.
- Las marcadas [MAS LEIDA] están en el bloque de lo más leído de un diario; las que varios diarios cubren a la vez también son fuertes.

Puntuá mentalmente cada noticia de 1 a 10 por: (a) coincide con una tendencia o con lo más leído, (b) afecta el bolsillo o la vida diaria, (c) emoción o curiosidad (orgullo, indignación, sorpresa), (d) se entiende y se cuenta bien en 50 segundos, (e) se puede ilustrar con fotos que existen (hechos concretos, lugares, personas, equipos).
Reglas:
- LO QUE MÁS FUNCIONÓ EN NUESTRAS CUENTAS (datos reales de TikTok e Instagram de @nandunoticias.py): (1) emergencias en curso con imágenes reales (temporal, inundación, alertas, balance de afectados y evacuados): traen la mayoría de los seguidores nuevos; (2) historias humanas y solidarias (alguien ayuda, un gesto que conmueve, un rescate, orgullo paraguayo): son las que más retención tienen; (3) lo que no funcionó: ofertas y descuentos, trámites de aguinaldo, inauguraciones de locales y fútbol de rutina.
- DISTRIBUCIÓN OBLIGATORIA dentro de tu lista de {cantidad} (de ellas saldrán los 5 videos de la tanda, así que respetá estas proporciones): al menos {min_pos} noticias POSITIVAS con gente real (solidaridad, ayuda, superación, rescate de animales, orgullo paraguayo, cultura, emprendedores, un logro, una buena noticia); como máximo 1 de economía, ofertas, descuentos, aguinaldo, inauguraciones o promociones de empresas, y solo si es muy fuerte; como máximo {max_fut} de fútbol.
- EMERGENCIAS: mientras haya una emergencia en curso (temporal, crecida del río, alerta meteorológica), incluí 1 o 2 de lo más fuerte y reciente, contadas con respeto y con datos oficiales (alertas, evacuados, ayuda, cortes de servicio); evitá solo el morbo y las imágenes de víctimas.
- FÚTBOL: solo lo que mueve de verdad al hincha: goles y resultados de clásicos, la Albirroja, un fichaje grande, un paraguayo que triunfa afuera. Descartá el fútbol de rutina (inhibiciones, sorteos de fase previa, fechas de partidos, rumores de fichajes menores).
- Completá el resto repartiendo ámbitos distintos (sociedad, curiosidades, mascotas y animales, salud y bienestar, tecnología, entretenimiento, deporte no futbolero, política que afecta a la gente). Nunca dos del mismo ámbito o de la misma institución.
- No repitas el tema ni la institución de lo ya enviado hoy, ni siquiera con un hecho distinto (por ejemplo, otra nota más de ANDE, de una crecida o del mismo jugador).{ya_txt}
- PUNTAJE SEGÚN LO QUE MIDIÓ NUESTRO PROPIO CANAL (últimos días): subí (8-10) emergencias en curso con imágenes reales, historias de animales o de gente ayudándose, cambios concretos que afectan la vida diaria (cierres de frontera, cortes, nuevas medidas) y paraguayos que triunfan afuera (título, gol, fichaje grande). Bajá (3-5) el fútbol de rutina (sorteos, inhibiciones, fichajes menores, partidos sin gol histórico), las ofertas de supermercados, la inflación o cifras económicas sin efecto directo en el bolsillo, y la farándula o bienestar sin gancho fuerte: ahí la gente salta en los primeros 3 segundos.
- Evitá tragedias con morbo, contenido sexual o muy sensible, y duplicados (si varias fuentes tratan lo mismo, elegí una sola vez).
- Evitá notas de opinión, notas de archivo y noticias internacionales sin conexión con Paraguay.{extra}

Noticias:
{texto}

Respondé SOLO JSON: {{"elegidas": [{{"n": numero, "puntaje": 1-10 (relevancia real para Paraguay hoy: impacto en mucha gente, urgencia, interés), "motivo": "por qué va a funcionar, en 8 palabras"}}, ...]}} ordenadas de mayor a menor potencial. Puntuá con severidad: 8-10 solo lo realmente importante o muy llamativo; menos de 6 = no vale un video."""
    try:
        bruto = _gemini(prompt)
        res = bruto if isinstance(bruto, list) else (bruto.get("elegidas") or next(iter(bruto.values()), []))
        idx, motivos, puntajes = [], {}, {}
        for x in res:
            i = x.get("n") if isinstance(x, dict) else x
            if isinstance(i, int) and 0 <= i < len(lista) and i not in idx:
                idx.append(i)
                if isinstance(x, dict):
                    motivos[i] = x.get("motivo", "")
                    try:
                        puntajes[i] = float(x.get("puntaje", 7))
                    except (TypeError, ValueError):
                        puntajes[i] = 7.0
        elegidas = []
        for i in idx[:cantidad]:
            n = dict(lista[i]); n["motivo"] = motivos.get(i, ""); n["puntaje"] = puntajes.get(i, 7.0); elegidas.append(n)
        fuertes = [n for n in elegidas if n["puntaje"] >= RELEVANCIA_MIN]   # umbral de relevancia: pocos videos buenos antes que muchos flojos
        if len(fuertes) >= 2:
            if len(fuertes) < len(elegidas):
                print(f"   relevancia: descarto {len(elegidas) - len(fuertes)} noticia(s) con puntaje < {RELEVANCIA_MIN}")
            elegidas = fuertes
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


def _sin_fuente(txt):
    """Quita cualquier 'Fuente: ...' de las descripciones (el editor no quiere citar la fuente)."""
    txt = re.sub(r"(?i)\s*[\(\[]\s*fuentes?\s*:[^\)\]\n]*[\)\]]", "", txt)
    txt = re.sub(r"(?i)[ \t]*\bfuentes?\s*:[^\n#.!?¿]*\.?", "", txt)
    txt = re.sub(r"([^\s#])(#\w)", r"\1 \2", txt)
    txt = re.sub(r"[ \t]+\n", "\n", txt)
    return re.sub(r"[ \t]{2,}", " ", txt).strip()


def _tokens(t):
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    return {w for w in t.split() if len(w) > 3}


def filtrar_repetidas(noticias, previas):
    """Quita las noticias que cuentan un hecho que YA se publicó (aunque sea de otro diario). `previas`: títulos/slug de lo ya enviado."""
    if not previas or not noticias:
        return noticias
    prev_tok = [_tokens(p) for p in previas]
    # 1) parecido de palabras (barato y seguro): casi el mismo titular
    quedan = []
    for n in noticias:
        tk = _tokens(n["titulo"])
        sim = max((len(tk & pt) / max(1, min(len(tk), len(pt))) for pt in prev_tok), default=0)
        if sim < 0.6:
            quedan.append(n)
    # 2) Gemini: mismo hecho dicho con otras palabras
    lista_n = "\n".join(f"{i}. {n['titulo']}" for i, n in enumerate(quedan[:150]))
    lista_p = "\n".join(f"- {p}" for p in previas)
    try:
        r = _gemini(f"""Ya enviamos estos videos (títulos o parte de la URL):
{lista_p}

Candidatas nuevas:
{lista_n}

Devolvé los números de las candidatas que cuentan el MISMO hecho que alguno de los ya enviados (mismo suceso, anuncio, partido, o la misma persona hablando del mismo tema o entrevista, aunque cambien las palabras o el diario).
Un tema parecido pero un hecho distinto NO cuenta. Si ninguna, lista vacía.
Respondé SOLO JSON: {{"repetidas": [..]}}""")
        rep = {int(i) for i in (r.get("repetidas") or []) if str(i).lstrip("-").isdigit()}
    except Exception as e:
        print("   ! repetidas (Gemini):", e)
        rep = set()
    fuera = [quedan[i]["titulo"] for i in sorted(rep) if 0 <= i < len(quedan)]
    for t in fuera:
        print("   repetida (mismo hecho ya enviado):", t[:90])
    return [n for i, n in enumerate(quedan) if i not in rep]


def misma_noticia(noticia, todas, maximo=5):
    """URLs de notas de otros diarios (de las que ya leímos hoy) que cuentan EL MISMO hecho."""
    otras = [n for n in _intercalar([x for x in todas if x["url"] != noticia["url"]], 200)]
    if not otras:
        return []
    lista = "\n".join(f"{i}. [{n['fuente']}] {n['titulo']}" for i, n in enumerate(otras))
    try:
        r = _gemini(f"""Noticia base: "{noticia['titulo']}"
De esta lista, devolvé los números de las notas que cuentan EXACTAMENTE el mismo hecho (mismo suceso, partido, anuncio o persona en el mismo
momento). No incluyas temas parecidos ni del mismo tema general. Si no hay ninguna, lista vacía.
{lista}
Respondé SOLO JSON: {{"indices": [..]}}""")
        idx = [int(i) for i in (r.get("indices") or []) if str(i).lstrip("-").isdigit()]
    except Exception as e:
        print("   ! misma noticia (Gemini):", e)
        return []
    return [otras[i]["url"] for i in idx if 0 <= i < len(otras)][:maximo]


def guion(noticia, contexto, tanda, es_futbol):
    saludo = "Nunca saludes: nada de 'buen día', 'buenas tardes', 'buenas noches' ni 'hola'. Arrancá directo con el gancho"
    if noticia.get("n_fotos", 9) <= 1:     # una sola foto: video corto, que no se haga pesado
        largo = "unos 26-30 segundos (entre 70 y 80 palabras); es una noticia con poco material, andá al grano"
    else:
        largo = "unos 36-40 segundos (entre 100 y 115 palabras); en video corto gana el que no sobra ni una frase"
    if os.getenv("LARGO_SEG", "").isdigit():             # pedido del editor: noticia importante, video más largo
        seg = int(os.environ["LARGO_SEG"])
        largo = f"unos {seg} segundos (entre {int(seg * 2.7)} y {int(seg * 2.9)} palabras); es una noticia importante con mucho material: desarrollá los hechos con orden (qué pasó, cómo, quiénes, qué se sabe y qué falta saber), sin relleno y sin repetir" + ("" if os.getenv("TEMAS") else ", y con tono sobrio y respetuoso")
    prompt = f"""Sos guionista estrella de videos verticales de noticias para el público de Paraguay (TikTok, Reels, Shorts). {saludo}.
Escribí el guion de UN video de {largo} sobre esta noticia. Se lo va a leer una voz en off, así que tiene que sonar a una persona CONTANDO ALGO A UN AMIGO, no a un locutor leyendo un diario.

TITULAR (solo referencia, no lo copies): {noticia['titulo']}
{('CORRECCIÓN DEL EDITOR (obligatoria, tiene prioridad sobre el texto): ' + noticia['correccion']) if noticia.get('correccion') else ''}
TEXTO DE REFERENCIA (usalo solo para entender los hechos):
{contexto or '(sin texto; basate solo en el titular y no inventes datos)'}

ESTRUCTURA (obligatoria):
1. GANCHO (máx. 6 palabras, las dos primeras ya son el hecho: una cifra, un nombre o una imagen; se dice en los primeros 2 segundos; es lo único que decide si se quedan: la gente se va a los 3-5 segundos). Primera frase = el momento más fuerte de la noticia, ya empezada la acción, sin introducción: una cifra, un nombre propio, una consecuencia o una imagen concreta ("Un camión quedó hundido hasta el techo."; "Siete muertos en una sola noche."). Tiene que dejar una pregunta abierta que se cierra más adelante (por qué, quién, cuánto) y cumplirse en el desarrollo. Nada de "Hola", "Atención", "Última hora", "¿Sabías que?" ni contexto previo. Si el hecho es un golpe, el gancho es el golpe. Si la noticia es positiva o humana, abrí con la persona o el gesto ("Le regaló su único vaso de dulce."). Que la primera palabra ya sea del hecho (nunca "Esto", "Hoy", "Mirá esto"). Si tenemos imágenes fuertes, el gancho describe lo que se VE en el primer plano. RE-GANCHO: la segunda o tercera frase (hacia los 7-8 segundos) tiene que volver a abrir la curiosidad con un dato nuevo o una pregunta que se responde recién al final del desarrollo.
2. QUÉ PASÓ: lo central en 2-3 frases cortas, con el dato más fuerte.
3. POR QUÉ TE IMPORTA: qué cambia para la gente, para el hincha, para el bolsillo. Esto es lo que engancha.
4. UN DETALLE que casi nadie nota o un giro (solo si sale del texto).
5. CIERRE: tres frases y nada más. Primero una pregunta directa sobre el tema para que comenten ("¿Y vos qué pensás?", "¿Te afecta?", "¿Quién gana el clásico?"); podés retomar una palabra del gancho DENTRO de esa pregunta. Segundo, una frase corta e invitación a comentar o a opinar, SIN pedir que lo manden a un amigo, familiar o conocido y SIN "etiquetá" ni "compartilo con" ("Dejame tu opinión en los comentarios", "Contame qué pensás abajo"). Última frase del video, siempre: pedido corto de que NOS SIGAN ("seguinos para no perderte nada"). Después de "seguinos" NO se dice nada más: ni un dato, ni un resumen, ni repetir la noticia. Es TikTok/Instagram: NUNCA digas "unite", "sumate" ni "canal"; decí siempre "seguinos".

FIDELIDAD (obligatoria): TODO lo que digas tiene que estar en el TEXTO DE REFERENCIA o en el titular. No inventes deseos, sueños, motivos, emociones ni contexto del protagonista ("su sueño europeo", "con toda la ilusión", etc.) y no interpretes: contá solo los hechos. Revisá que no haya contradicciones (si se va a México, no hables de Europa). Si el texto no lo dice, no lo digas.

ESTILO:
- INFORMAL de verdad: como si le contaras la noticia a un amigo en la rueda de tereré. Contracciones y oralidad ("mirá", "fijate", "ojo", "nada menos", "así nomás"), sin tono de noticiero ni de comunicado. Sin gritar ni exagerar: cercano, no chabacano.
- Cuando el dato viene de un organismo oficial (Meteorología, Bomberos, ANDE, COE, Ministerios), decilo UNA vez en el guion ("según Meteorología", "dice la ANDE"); es una institución, no un medio de prensa.
- Español paraguayo natural y cercano; voseo ("vos", "tenés", "mirá", "fijate") sin exagerar, sin lunfardo argentino.
- PROHIBIDAS las jergas de otros países o de comentarista deportivo inventadas: "bravero", "cruce bravero", "crack", "chévere", "bárbaro", "pibe", "guay", "padrísimo", "chingón", "al tiro", "de pelos", "la rompió toda". En Paraguay se dice "partido duro/parejo/caliente", "clásico", "choque", "un golazo", "se la jugó". Para los equipos usá los apodos que se usan acá (el Decano, el Ciclón, la Academia, el Franjeado, el Gumarelo, el Kure, el Tricolor) solo si los conocés con seguridad; si no, el nombre normal.
- Frases MUY cortas (6-14 palabras). Mezclá frases cortas con alguna un poco más larga para dar ritmo. Usá comas y puntos para marcar las pausas.
- Palabras de todos los días. Cero lenguaje de comunicado oficial ni de diario ("se informó", "cabe destacar", "en ese contexto").
- Podés usar conectores neutros como "ojo", "ahora bien", "fijate", pero no más de dos.
- El tono acompaña la noticia: NUNCA digas "lo mejor es que", "lo bueno es que", "y acá viene lo bueno" ni calificativos positivos cuando el hecho es malo, polémico, triste o ridículo (accidentes, inundaciones, protestas, escándalos, heridos). Si hay un giro, presentalo con "ojo" o "ahora bien".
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
- "entidades": 3 a 5 búsquedas en ESPAÑOL, concretas, para encontrar fotos REALES de lo que aparece en la noticia (clubes, estadios, instituciones, lugares, personas públicas conocidas, objetos). Ej: "Club Olimpia estadio Manuel Ferreira", "ANDE Paraguay", "Río Paraguay Asunción costanera".
- "imagenes": 4 búsquedas de stock en INGLÉS, de 3-5 palabras y MUY específicas del hecho (no genéricas). Ej: "construction workers power line repair", no "city".
- "hashtags": 7 hashtags (con #), mezcla de #Paraguay y del tema.
- "descripcion": 1-2 frases para el pie del post, con una pregunta; sin nombrar medios.
- "texto_tiktok": descripción para TikTok: UNA línea corta con gancho (máx. 90 caracteres) + 4 o 5 hashtags (#Paraguay y del tema, sin #fyp genéricos en exceso). Sin nombrar medios. NUNCA escribas "Fuente:" ni cites de dónde sale la noticia.
- "texto_instagram": descripción para Reels: 2 líneas cortas (gancho + pregunta para comentar y compartir, p. ej. "Contanos qué pensás"'), una línea en blanco y 8 a 10 hashtags (#Paraguay, #Noticias y del tema). Sin nombrar medios. NUNCA escribas "Fuente:" ni cites de dónde sale la noticia.

- "datos": hasta 2 cifras CLAVE que aparezcan textualmente en la noticia (cantidad de personas, montos, porcentajes, temperaturas, resultados). Cada una: {{"valor": "1.691 mm", "etiqueta": "LLUVIA ACUMULADA EN EL AÑO", "dicho_como": "mil seiscientos noventa y uno milímetros"}}. "valor" corto (máx. 12 caracteres), "etiqueta" en mayúsculas de máx. 4 palabras, y "dicho_como" = las palabras EXACTAS de tu guion en las que se dice esa cifra (copiadas tal cual, 2 a 6 palabras). Si la noticia no trae cifras, []. NUNCA inventes una cifra.
- "tema_liviano": true si la noticia es sencilla, positiva o de servicio (clima, tránsito normal, precios, eventos, cultura, curiosidades, economía cotidiana, trámites, tecnología, concursos); false si trata de muertes, accidentes, delitos, violencia, tragedias, emergencias o salud pública grave, política conflictiva, escándalos o cualquier tema delicado o triste.
- "lugar": la ciudad paraguaya principal de la noticia si hay una (ej: "Asunción", "Ciudad del Este", "Encarnación"), o "" si no hay.
- "portada": un titular de portada que enganche, MUY corto (máximo 7 palabras, sin punto final), con número, conflicto, urgencia o pregunta cuando sea posible. Mismo rigor que el resto: nada falso ni exagerado.
Respondé SOLO JSON con las claves: titulo, guion, entidades, imagenes, hashtags, descripcion, texto_tiktok, texto_instagram, datos, tema_liviano, lugar, portada."""
    d = _gemini(prompt)
    if os.getenv("LARGO_SEG", "").isdigit():             # video largo pedido: si el guion quedó corto, se reescribe más completo (hasta 3 veces)
        minimo = int(int(os.environ["LARGO_SEG"]) * 2.6)
        for _ in range(3):
            n_pal = len(str(d.get("guion", "")).split())
            if n_pal >= minimo:
                break
            print(f"   guion corto ({n_pal} palabras, mínimo {minimo}): lo pido más completo")
            d = _gemini(prompt + f"\n\nIMPORTANTE: tu guion anterior tuvo solo {n_pal} palabras y es DEMASIADO CORTO. El guion debe tener ENTRE {minimo} Y {minimo + 25} PALABRAS (cuentalas). Desarrollá más los hechos confirmados de TODAS las fuentes: qué pasó, cuándo y dónde, quiénes iban en cada lancha, cuántos muertos, quién desapareció, qué hicieron los equipos de rescate, la reacción del club y de las familias, y qué falta saber. Sin inventar nada y sin repetir ideas. Mantené el cierre con 'seguinos' al final.")
    d["guion"] = _sin_medios(re.sub(r"\s+", " ", d["guion"]).strip())
    d["guion"] = re.sub(r"(?i)\b(un[ií]te|sum[aá]te|suscrib[ií]te)( ahora)? (a|al|en el) (nuestro )?canal\b", "seguinos", d["guion"])
    d["guion"] = re.sub(r"(?i)\b(y )?lo (mejor|bueno)( de todo)? es que\b", "y ojo, que", d["guion"])
    d["guion"] = re.sub(r"(?i)\bcruces? braver[oa]s?\b", "choque duro", d["guion"])
    d["guion"] = re.sub(r"(?i)\bbraver[oa]s?\b", "duro", d["guion"])
    frases = re.split(r"(?<=[.!?])\s+", d["guion"])
    for i, f in enumerate(frases):                        # "seguinos" es siempre lo último: después no se repite nada de la noticia
        if re.search(r"(?i)\bseguinos\b", f) and i < len(frases) - 1:
            d["guion"] = " ".join(frases[: i + 1])
            break
    d = _corregir(d)
    d["titulo"] = _sin_medios(d.get("titulo", noticia["titulo"]), False)[:70]
    d["descripcion"] = _sin_medios(d.get("descripcion", ""), False)
    d["descripcion"] = _sin_fuente(d["descripcion"])
    for k in ("texto_tiktok", "texto_instagram"):
        d[k] = _sin_fuente(_sin_medios(str(d.get(k) or ""), False))
    return d


def _corregir(d):
    """Segunda pasada de corrección: ortografía, tildes y puntuación (se mantiene el voseo paraguayo y las cifras)."""
    try:
        r = _gemini(f"""Sos corrector de estilo en español rioplatense/paraguayo. Corregí SOLO ortografía, tildes (incluí mayúsculas), puntuación y
concordancia en estos textos. NO cambies el sentido, las cifras, los nombres propios ni el voseo (mirá, sabés, tenés). No agregues ni quites ideas.
Devolvé SOLO JSON con las mismas claves: {{"titulo": "...", "guion": "...", "portada": "...", "datos": [{{"valor": "...", "etiqueta": "...", "dicho_como": "..."}}]}}

{json.dumps({k: d.get(k) for k in ("titulo", "guion", "portada", "datos")}, ensure_ascii=False)}""")
        if isinstance(r, dict) and len(str(r.get("guion", ""))) > 0.8 * len(d["guion"]):
            for k in ("titulo", "guion", "portada", "datos"):
                if r.get(k):
                    d[k] = r[k]
    except Exception as e:
        print("   ! corrección ortográfica:", type(e).__name__, e)
    return d


def protagonista(titulo):
    """Si el titular trata de UNA persona concreta con nombre, devuelve {"nombre", "quien"}; si no, {}."""
    try:
        r = _gemini(f"""Titular: {titulo}
Si el titular trata principalmente de UNA persona concreta con nombre propio (jugador, técnico, político, artista, etc.), respondé
{{"nombre": "nombre y apellido", "quien": "qué es (ej: futbolista hombre de Olimpia)"}}. Si no, {{"nombre": ""}}. Solo JSON.""")
        if isinstance(r, dict) and str(r.get("nombre", "")).strip():
            return {"nombre": str(r["nombre"]).strip(), "quien": str(r.get("quien", "")).strip()}
    except Exception as e:
        print("   ! protagonista:", e)
    return {}


def curar_imagenes(titulo, guion, candidatas, sujeto=None):
    """Visión de Gemini: de las fotos candidatas [(ruta, miniatura_bytes)], devuelve los índices que sirven para
    ilustrar la noticia, en el orden en que mejor acompañan el relato. Si la visión falla devuelve None."""
    if not candidatas:
        return []
    import base64
    bloque_sujeto, campo_sujeto = "", ""
    if sujeto:
        bloque_sujeto = (f'La noticia trata de {sujeto["nombre"]} ({sujeto.get("quien", "")}). Para cada imagen que sirve indicá "es_sujeto": true si por el contexto '
                         f'(sexo, rol, camiseta, escena) podría mostrar a esa persona, y false si muestra a otra persona o a otro tema (por ejemplo un familiar, un paisaje o una escena sin relación). '
                         f'Si la imagen muestra otro deporte u otra actividad que la de esa persona (por ejemplo rugby cuando es futbolista), es false. '
                         f'No identifiques a nadie por su cara: juzgá solo por el contexto visible.\n')
        campo_sujeto = ', "es_sujeto": true'
    temas = [t.strip() for t in os.getenv("TEMAS", "").split("|") if t.strip()]
    bloque_temas, campo_tema = "", ""
    if len(temas) > 1:
        lista = "; ".join(f"{k} = {t}" for k, t in enumerate(temas))
        bloque_temas = (f'ESTE VIDEO TIENE {len(temas)} TEMAS EN ORDEN ({lista}). Para cada imagen que sirve indicá "tema": el número del tema al que PERTENECE de forma clara '
                        f'(por sus camisetas, escudos, estadio, hinchada, dirigentes, marca y colores del club: un jugador con la camiseta de un club, su hinchada o sus dirigentes pertenecen a ESE tema). '
                        f'Una imagen que no sea claramente de uno de los temas NO sirve. Nunca pongas en un tema una foto de otro club. "orden" debe ir primero con todas las del tema 0, luego las del tema 1, etc.\n')
        campo_tema = ', "tema": 0'
    partes = [{"text": f"""Noticia: {titulo}
Relato del video: {guion}

Te paso {len(candidatas)} imágenes numeradas del 0 al {len(candidatas) - 1}. Para cada una decí en pocas palabras qué se ve y si SIRVE para ilustrar ESTA noticia.
SIRVE solo si muestra el hecho CONCRETO de ESTA noticia: las personas, el lugar, el objeto o la escena que describe el relato (o, si no hay foto del hecho, al protagonista, club o institución de la noticia).
Una foto del mismo TIPO de hecho pero de OTRO hecho NO sirve (otro accidente, otro operativo, otro partido, otra calle, otro político): por parecida que sea, es de otra noticia. {"MODO TEMA (pedido del editor para esta noticia): es una noticia temática; SIRVEN también las fotos del mismo fenómeno o emergencia que se cuenta (por ejemplo calles inundadas o rescates en las mismas inundaciones) y de la institución que habla (conferencias o autoridades del organismo de la noticia), aunque no muestren el caso puntual. Siguen sin servir las fotos de otro tema, otra época o de otro país." if os.getenv("FOTOS_TEMA") else "Ante la duda, NO sirve; es mejor un video con menos imágenes que una imagen equivocada."}
NO SIRVE si es un logo, una publicidad, una captura de texto o un comunicado, una infografía ilegible, una foto de otro tema o sin relación
(una ciudad cualquiera cuando se habla de un club), una imagen muy borrosa, desenfocada o de baja calidad, una captura de pantalla de televisión (con zócalos, barras de texto, logos de canal, pantalla dividida o gráficos encima), o si tiene una marca de agua de otro medio muy grande.
{bloque_sujeto}Para cada imagen indicá también "tipo": "foto" si es una fotografía real de una escena o de personas, o "grafico" si es una captura de pantalla, widget, infografía, pronóstico, tabla o texto sobre fondo;
y "cortada": true si el contenido está visiblemente CORTADO en algún borde de la imagen original (letras o números partidos por el borde, una cabeza o una cara tocada o cortada por el borde aunque sea un poco, un brazo o un objeto principal sin terminar), false si se ve completa.
Luego ordená las que sirven según el orden en que mejor acompañan el relato (de la más representativa a la menos). La PRIMERA tiene que ser una fotografía real ("foto") que se vea completa: nunca abras con un gráfico, una captura o una imagen cortada.
Además, para cada imagen que sirve, indicá "fx": la posición horizontal del sujeto principal (0.0 = borde izquierdo, 0.5 = centro, 1.0 = borde derecho), para poder recortarla en vertical sin cortar lo importante.
Además, para cada imagen que sirve, indicá "caja": [x0,y0,x1,y1] (valores de 0 a 1) = el recuadro que contiene ENTERO al sujeto principal: cabeza completa con pelo/gorra, brazos y manos levantadas y los objetos que sostiene o muestra (copa, trofeo, cartel, camiseta, balón), con un pequeño margen. Si hay varias personas protagonistas, un solo recuadro que las incluya a todas. Lo de esta caja nunca se puede cortar al encuadrar en vertical.
Además, para cada imagen que sirve, indicá en "roi" hasta 2 recuadros [x0,y0,x1,y1] (valores de 0 a 1) de detalles con valor periodístico que se puedan mostrar como un plano más cercano (una cara, un objeto clave, un cartel legible, la acción principal). Cada recuadro debe cubrir entre el 30 % y el 60 % de la imagen y no cortar al sujeto. Si no hay detalles buenos, [].
{bloque_temas}Respondé SOLO JSON: {{"analisis": [{{"i": 0, "ve": "descripción corta", "sirve": true{campo_tema}, "tipo": "foto", "cortada": false, "fx": 0.5, "caja": [0.2,0.05,0.8,0.95], "roi": [[0.1,0.1,0.6,0.7]]{campo_sujeto}}}], "orden": [indices que sirven, en orden]}}"""}]
    for i, (_, jpg) in enumerate(candidatas):
        partes.append({"text": f"Imagen {i}:"})
        partes.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}})
    try:
        res = _gemini(partes)
        for a in res.get("analisis", []):
            try:
                if isinstance(a.get("fx"), (int, float)) and 0 <= a.get("i", -1) < len(candidatas):
                    FOCOS[candidatas[a["i"]][0]] = max(0.0, min(1.0, float(a["fx"])))
                cj = a.get("caja")
                if isinstance(cj, list) and len(cj) == 4 and all(isinstance(v, (int, float)) for v in cj):
                    x0, y0, x1, y1 = [max(0.0, min(1.0, float(v))) for v in cj]
                    if x1 - x0 > 0.05 and y1 - y0 > 0.05 and 0 <= a.get("i", -1) < len(candidatas):
                        CAJAS[candidatas[a["i"]][0]] = [x0, y0, x1, y1]
                rr = []
                for r in (a.get("roi") or [])[:2]:
                    if isinstance(r, list) and len(r) == 4 and all(isinstance(v, (int, float)) for v in r):
                        x0, y0, x1, y1 = [max(0.0, min(1.0, float(v))) for v in r]
                        if 0.25 <= (x1 - x0) * (y1 - y0) <= 0.65 and x1 > x0 and y1 > y0:
                            rr.append([x0, y0, x1, y1])
                if rr and a.get("sirve") and 0 <= a.get("i", -1) < len(candidatas):
                    ROIS[candidatas[a["i"]][0]] = rr
            except Exception:
                pass
            if sujeto and a.get("sirve") and a.get("es_sujeto") and 0 <= a.get("i", -1) < len(candidatas):
                SUJETO_OK.add(candidatas[a["i"]][0])
            print(f"      img {a.get('i')}: {'OK ' if a.get('sirve') else 'NO '}{'(protagonista) ' if sujeto and a.get('es_sujeto') else ''} {str(a.get('ve', ''))[:80]}")
        out = []
        for i in res.get("orden", res.get("validas", [])):
            if isinstance(i, int) and 0 <= i < len(candidatas) and i not in out:
                out.append(i)
        if len(temas) > 1:
            tm = {a.get("i"): a.get("tema") for a in res.get("analisis", []) if isinstance(a, dict) and a.get("sirve")}
            grupos = [[i for i in out if tm.get(i) == k] for k in range(len(temas))]
            print("      imágenes por tema:", {temas[k]: len(g) for k, g in enumerate(grupos)})
            if all(grupos):
                cupo = min(min(len(g) for g in grupos), 4)      # mismo número por tema: el tiempo del video queda parejo
                out = [i for g in grupos for i in g[:cupo]]
            else:
                print("      ! falta material de algún tema")
                out = [i for g in grupos for i in g]
        tipo = {a.get("i"): (str(a.get("tipo", "foto")).lower(), bool(a.get("cortada"))) for a in res.get("analisis", []) if isinstance(a, dict)}
        # un gráfico o captura con el contenido cortado no se usa; y se abre siempre con una foto real y completa
        descartadas = [i for i in out if tipo.get(i, ("foto", False))[0] != "foto" and tipo.get(i, ("foto", False))[1]]
        if descartadas and len(out) - len(descartadas) >= 1:
            print(f"      descarto {len(descartadas)} gráfico(s) con el contenido cortado")
            out = [i for i in out if i not in descartadas]
        fotos_reales = [i for i in out if tipo.get(i, ("foto", False))[0] == "foto" and not tipo.get(i, ("foto", False))[1]]
        if fotos_reales and out and out[0] not in fotos_reales:
            out = [fotos_reales[0]] + [i for i in out if i != fotos_reales[0]]
            print("      la primera imagen pasa a ser una foto real y completa")
        return out
    except Exception as e:
        print("   ! no pude revisar las imágenes con visión:", e)
        return None


def broll(titulo, guion):
    """¿Sirven clips de stock genéricos para ilustrar esta noticia? Solo si la escena es genérica (comida, lugares, mercado, tecnología, naturaleza,
    gente trabajando), NUNCA si trata de una persona, un equipo, un partido o un hecho puntual identificable."""
    try:
        r = _gemini(f"""Noticia: {titulo}
Relato: {guion}
¿Se puede ilustrar con videos de stock genéricos sin mentir ni confundir (por ejemplo: comida, un mercado, una ruta, turismo, tecnología, naturaleza, gente trabajando)?
Respondé aplica=false si trata de una persona concreta, un equipo, un partido, un político, un accidente o un suceso puntual que el stock no puede mostrar.
Si aplica, dame 4 búsquedas en INGLÉS de 2-4 palabras, sin nombres propios, de escenas que encajen de verdad.
Respondé SOLO JSON: {{"aplica": true/false, "consultas": ["..."]}}""")
        if r.get("aplica") is True:
            return [q for q in r.get("consultas", []) if isinstance(q, str)][:4]
    except Exception as e:
        print("   ! broll:", e)
    return []


def consultas_stock(titulo, guion):
    """Segundo intento: búsquedas de stock en inglés que muestren la ESCENA de la noticia (qué se vería si hubiera una cámara ahí)."""
    try:
        r = _gemini(f"""Noticia: {titulo}
Relato: {guion}
Imaginá qué se vería en cámara en esta noticia (la escena, el lugar, la situación, la gente, los objetos).
Dame 6 búsquedas de fotos de stock en INGLÉS, de 2-4 palabras, que muestren esa escena de forma realista (sin nombres propios, sin marcas).
Ejemplos: para una crecida del río -> "river flood houses", "flooded street evacuation", "river water level rising".
Respondé SOLO JSON: {{"consultas": ["..."]}}""")
        return [q for q in r.get("consultas", []) if isinstance(q, str)][:6]
    except Exception as e:
        print("   ! consultas_stock:", e)
        return []
