"""Voz natural: Gemini TTS (gratis con tu misma clave) y, si falla, edge-tts de respaldo.
Devuelve (lista de (palabra, inicio, fin), duración)."""
import asyncio
import base64
import os
import re
import subprocess
import time
import wave

import requests

from config import SEGUNDOS_MAX, VOZ_GEMINI_NORMAL, VOZ_GEMINI_FUTBOL, VOZ_NORMAL, VOZ_FUTBOL
from render import duracion

VOCES_VARON = {"Enzo", "Rami"}
_TTS_MODELOS = []
_TTS_MALOS = set()
EVENTOS = []         # avisos para el editor (main.py los manda a Telegram): correcciones de audio que hizo el sistema


class VozNoDisponible(Exception):
    """La voz de Gemini no salió bien después de varias tomas. No se usa la voz de respaldo: se descarta la noticia."""


_ULTIMA = [0.0]      # momento de la última llamada de voz: el cupo gratis permite pocas por minuto

ESTILO = ("Leé este texto como un locutor joven de redes sociales de Paraguay: voz natural, cálida y cercana, "
          "con energía y ritmo ágil, pausas cortas en las comas y puntos, entonación que cambia (nada monótono ni robótico), "
          "y un poco más de emoción en el gancho inicial y en la pregunta final. "
          "Pronunciá con acento paraguayo neutro: la «ll» y la «y» suenan como una «y» suave, NUNCA como «sh» o «zh» (nada de entonación argentina ni rioplatense); mantené el mismo tono natural y cálido. "
          "No leas estas indicaciones en voz alta: empezá directamente con la primera palabra de la transcripción.\n\nTRANSCRIPCIÓN:\n")
ESTILO_VARON = ("Leé este texto como un locutor de noticiero paraguayo de Asunción: hombre, acento paraguayo bien marcado, no argentino; "
                "la «ll» y la «y» suenan como una «y» suave, NUNCA como «sh» o «zh». Voz clara, con energía y ritmo ágil, pausas cortas en las comas y puntos, "
                "entonación que cambia (nada monótono ni robótico), con un poco más de emoción en el gancho inicial y en la pregunta final. "
                "No leas estas indicaciones en voz alta: empezá directamente con la primera palabra de la transcripción.\n\nTRANSCRIPCIÓN:\n")
ESTILO_FUTBOL = ("Leé este texto como un relator de fútbol paraguayo joven, entusiasta, con pasión y ritmo, "
                 "pero natural y sin gritar de más; la entonación sube en las jugadas y los resultados. "
                 "Pronunciá con acento paraguayo neutro: la «ll» y la «y» suenan como una «y» suave, NUNCA como «sh» o «zh» (nada de entonación argentina ni rioplatense); mantené el mismo tono natural y cálido. "
                 "No leas estas indicaciones en voz alta: empezá directamente con la primera palabra de la transcripción.\n\nTRANSCRIPCIÓN:\n")


# ---------------------------------------------------------------- utilidades
def _estimar(texto, dur):
    """Reparte el tiempo entre palabras según su largo y las pausas de la puntuación."""
    ws = texto.split()
    pesos = []
    for w in ws:
        p = len(w) + 2
        if w.endswith((".", "?", "!", ":")):
            p += 7
        elif w.endswith((",", ";")):
            p += 3
        pesos.append(p)
    total = sum(pesos) or 1
    t, out = 0.05, []
    util = max(0.5, dur - 0.1)
    for w, p in zip(ws, pesos):
        d = util * p / total
        out.append((w, t, t + d * 0.85))
        t += d
    return out


def _pcm_a_wav(pcm, ruta, rate=24000):
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def _ffmpeg(args):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + args, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg: " + r.stderr[-500:])


# ---------------------------------------------------------------- Gemini TTS
def _modelos_tts(key):
    if _TTS_MODELOS:
        return [m for m in _TTS_MODELOS if m not in _TTS_MALOS]
    if os.getenv("GEMINI_TTS_MODEL"):
        _TTS_MODELOS.append(os.getenv("GEMINI_TTS_MODEL"))
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                         params={"key": key, "pageSize": 200}, timeout=30)
        nombres = [m["name"].split("/")[-1] for m in r.json().get("models", [])
                   if "tts" in m["name"] and "generateContent" in m.get("supportedGenerationMethods", [])]
        # los 'flash' primero (más cupo gratis), luego el resto, más nuevos antes
        nombres.sort(key=lambda n: ("flash" not in n, n), reverse=False)
        _TTS_MODELOS.extend(n for n in nombres if n not in _TTS_MODELOS)
    except Exception as e:
        print("   ! no pude listar modelos de voz:", e)
    for n in ("gemini-2.5-flash-preview-tts", "gemini-2.5-flash-tts"):
        if n not in _TTS_MODELOS:
            _TTS_MODELOS.append(n)
    print("   modelos de voz:", _TTS_MODELOS[:4])
    return [m for m in _TTS_MODELOS if m not in _TTS_MALOS]


def _gemini_tts(texto, voz, futbol, wav):
    key = os.environ["GEMINI_API_KEY"].strip()
    texto = re.sub(r"(?<=\w)[’´`‘ʼʻ′](?=\w)", "'", texto)       # saltillo guaraní (chaco'i, ñandu'i): siempre con el apóstrofo recto, que es el que Gemini lee bien
    prompt = (ESTILO_FUTBOL if futbol else (ESTILO_VARON if voz in VOCES_VARON else ESTILO)) + texto
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz}}}}}
    for modelo in _modelos_tts(key):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
        for i in range(4):
            falta = 22 - (time.time() - _ULTIMA[0])
            if falta > 0:
                time.sleep(falta)                       # separar las llamadas evita casi todos los 429 por minuto
            _ULTIMA[0] = time.time()
            try:
                r = requests.post(url, params={"key": key}, json=body, timeout=(15, 120))
            except requests.exceptions.RequestException as e:
                print(f"   ! voz Gemini sin respuesta ({type(e).__name__}), intento {i + 1}")
                time.sleep(5 * (i + 1))
                continue
            if r.status_code == 200:
                try:
                    parte = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
                    pcm = base64.b64decode(parte["data"])
                    rate = 24000
                    m = re.search(r"rate=(\d+)", parte.get("mimeType", ""))
                    if m:
                        rate = int(m.group(1))
                    if len(pcm) < rate * 2:   # menos de 1 s: algo salió mal
                        raise ValueError("audio vacío")
                    seg = len(pcm) / (rate * 2)
                    minimo = max(3.0, 0.5 * len(texto.split()) / 2.8)     # ~2,8 palabras/s; menos de la mitad = audio cortado
                    if seg < minimo:
                        raise ValueError(f"audio cortado: {seg:.1f}s para {len(texto.split())} palabras (mínimo {minimo:.1f}s)")
                    _pcm_a_wav(pcm, wav, rate)
                    return True
                except Exception as e:
                    print(f"   ! audio Gemini raro ({modelo}):", e, r.text[:200])
                    time.sleep(3)
                    continue
            if r.status_code == 404 or (r.status_code == 400 and "not found" in r.text.lower()):
                print(f"   ! modelo de voz {modelo} no sirve ({r.status_code})")
                _TTS_MALOS.add(modelo)
                break
            if r.status_code in (429, 500, 503):
                espera = 20 * (i + 1)
                print(f"   ! voz Gemini {r.status_code}, espero {espera}s: {r.text[:150]}")
                time.sleep(espera)
                continue
            print("   ! voz Gemini error", r.status_code, r.text[:250])
            _TTS_MALOS.add(modelo)
            break
    return False


def _recortar_y_ajustar(wav, mp3):
    """Quita silencios de los extremos, normaliza volumen y, si pasa del límite, acelera un poco (sin cambiar el tono)."""
    recorte = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse,"
               "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,areverse")
    limpio = wav + ".trim.wav"
    _ffmpeg(["-i", wav, "-af", recorte, limpio])          # dos pasos: encadenar todo junto cuelga loudnorm
    # filtro de graves y entrada suave (20 ms) para eliminar el «clic» o golpe que a veces trae el audio de Gemini al empezar
    _ffmpeg(["-i", limpio, "-af", "highpass=f=70,afade=t=in:st=0:d=0.02,adelay=250:all=1,loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "libmp3lame", "-b:a", "160k", mp3])   # 0,25 s de aire antes de la primera palabra
    os.remove(limpio)
    dur = duracion(mp3)
    if dur > SEGUNDOS_MAX - 0.5:
        factor = min(1.35, dur / (SEGUNDOS_MAX - 1.0))
        print(f"   audio {dur:.1f}s > {SEGUNDOS_MAX}s, acelero x{factor:.2f}")
        tmp = mp3 + ".tmp.mp3"
        _ffmpeg(["-i", mp3, "-af", f"atempo={factor:.3f}", "-c:a", "libmp3lame", "-b:a", "160k", tmp])
        os.replace(tmp, mp3)
        dur = duracion(mp3)
    return dur


# ---------------------------------------------------------------- edge-tts (respaldo)
async def _edge(texto, voz, rate, mp3):
    import edge_tts
    com = edge_tts.Communicate(texto, voz, rate=rate, boundary="WordBoundary")
    palabras = []
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                ini = ch["offset"] / 1e7
                palabras.append((ch["text"], ini, ini + ch["duration"] / 1e7))
    return palabras


def _sintetizar(texto, voz_, rate, mp3):  # nombre usado por las pruebas
    return _edge(texto, voz_, rate, mp3)


def _edge_completo(texto, futbol, mp3):
    voz_ = VOZ_FUTBOL if futbol else VOZ_NORMAL
    for rate in ["+0%", "+8%", "+15%", "+22%"]:
        palabras = asyncio.run(_sintetizar(texto, voz_, rate, mp3))
        dur = duracion(mp3)
        if dur <= SEGUNDOS_MAX:
            break
        print(f"   audio {dur:.1f}s > {SEGUNDOS_MAX}s, acelero ({rate})")
    if len(palabras) < len(texto.split()) * 0.6:
        palabras = _estimar(texto, dur)
    return palabras, dur


def _quitar_preambulo(texto, mp3):
    """Gemini a veces lee en voz alta las indicaciones de estilo antes del guion. Se reconoce el audio, se busca dónde
    empieza de verdad el guion y se corta todo lo anterior (y lo que sobre al final). Devuelve (recortó, duración)."""
    try:
        import alineacion
        rec = alineacion.reconocer(mp3)
        if not rec:
            return False, duracion(mp3)
        g = [alineacion._norm(w) for w in texto.split()]
        r = [alineacion._norm(w[0]) for w in rec]
        g = [w for w in g if w]
        ini = None
        for i in range(len(r)):
            ok = sum(1 for k in range(min(4, len(g))) if i + k < len(r) and r[i + k] == g[k])
            if ok >= 3 or (len(g) < 4 and ok == len(g)):
                ini = i
                break
        if ini is None:
            return False, duracion(mp3)
        t0 = rec[ini][1]
        fin = None
        for j in range(len(r) - 1, ini, -1):
            if sum(1 for k in range(1, min(4, len(g)) + 1) if j - k + 1 >= 0 and r[j - k + 1] == g[-k]) >= 2:
                fin = rec[j][2]
                break
        dur = duracion(mp3)
        corta_ini = t0 > 0.5                       # con el aire de 0,25 s lo normal es empezar a hablar antes: si hay más, hay ruido o aire sobrante
        corta_fin = fin is not None and dur - fin > 2.0
        if not (corta_ini or corta_fin):
            return False, dur
        era_preambulo = t0 > 1.0
        args = ["-i", mp3]
        if corta_ini:
            args += ["-ss", f"{max(0.0, t0 - 0.15):.2f}"]
        if corta_fin:
            args += ["-to", f"{fin + 0.5:.2f}"]
        tmp = mp3 + ".tmp.mp3"
        _ffmpeg(args + ["-af", "highpass=f=70,afade=t=in:st=0:d=0.02,adelay=250:all=1", "-c:a", "libmp3lame", "-b:a", "160k", tmp])
        os.replace(tmp, mp3)
        if era_preambulo or corta_fin:
            print(f"   ! la voz leyó indicaciones de estilo: recorté {t0:.1f}s al inicio" + (f" y {dur - fin:.1f}s al final" if corta_fin else ""))
        else:
            print(f"   limpié {t0 - 0.4:.1f}s de ruido/aire antes de la primera palabra")
        return (era_preambulo or corta_fin), duracion(mp3)
    except Exception as e:
        print("   ! no pude revisar el preámbulo:", type(e).__name__, str(e)[:120])
        return False, duracion(mp3)


_PALABRAS_DE_ESTILO = ("locutor", "rioplatense", "pronuncia", "transcripcion", "indicaciones", "monotono", "robotico", "entonacion", "relator", "gancho")


def _verificar(texto, mp3):
    """Revisa que el audio diga el guion y nada más. Devuelve (ok, motivo, palabras reconocidas o None)."""
    import difflib

    import alineacion
    dur = duracion(mp3)
    g = [w for w in (alineacion._norm(x) for x in texto.split()) if w]
    esperado = len(g) / 2.8
    rec = alineacion.reconocer(mp3)
    if not rec:                                   # sin reconocimiento no se puede comparar: solo se mira el largo
        return dur <= esperado * 1.6 + 4, f"audio de {dur:.0f}s para ~{esperado:.0f}s esperados", None
    r = [alineacion._norm(w[0]) for w in rec]
    if dur > esperado * 1.6 + 4:
        return False, f"audio demasiado largo ({dur:.0f}s para ~{esperado:.0f}s esperados)", rec
    sm = difflib.SequenceMatcher(None, g, r, autojunk=False)
    cobertura = sum(n for _, _, n in sm.get_matching_blocks()) / max(1, len(g))
    if cobertura < 0.75:
        return False, f"el audio no coincide con el guion (dice solo el {cobertura:.0%})", rec
    if len(g) >= 8 and len(r) >= 8:                # que no se corte antes del final (la última pregunta / el cierre)
        cola = set(r[-10:])
        if sum(1 for w in g[-3:] if w in cola) < 2:
            return False, "el audio se corta antes del final del guion (faltan las últimas palabras)", rec
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        extra = sum(1 for w in r[j1:j2] if w) - (i2 - i1 if tag == "replace" else 0)
        if tag in ("insert", "replace") and extra >= 6:
            return False, "sobran palabras que no están en el guion: «" + " ".join(w[0] for w in rec[j1:j1 + 8]) + "…»", rec
    ajenas = [w for w in _PALABRAS_DE_ESTILO if w in r and w not in g]
    if ajenas:
        return False, "se oyen palabras de las indicaciones de estilo (" + ", ".join(ajenas) + ")", rec
    return True, "", rec


def _sincronizar(texto, mp3, dur):
    """Tiempos reales por palabra (reconocimiento + alineación con el guion); si falla, estimación por largo."""
    try:
        import alineacion
        rec = alineacion.reconocer(mp3)
        if rec:
            al = alineacion.alinear(texto, rec, dur)
            if al:
                print(f"   subtítulos sincronizados con la voz ({len(rec)} palabras reconocidas)")
                return al
    except Exception as e:
        print("   ! sincronización:", type(e).__name__, e)
    print("   subtítulos con tiempos estimados")
    return _estimar(texto, dur)


# ---------------------------------------------------------------- entrada principal
def sintetizar(texto, futbol, mp3):
    """Genera el audio en `mp3`. Devuelve (palabras con tiempos, duración).
    Cada toma se revisa antes de aceptarla; si no queda bien se repite (hasta 3 tomas). No se usa la voz de respaldo:
    si Gemini no logra una toma limpia, se lanza VozNoDisponible y esa noticia se descarta."""
    if os.getenv("GEMINI_API_KEY") and os.getenv("VOZ_MOTOR", "gemini") != "edge":
        voz_g = os.getenv("VOZ_FORZADA") or os.getenv("VOZ_GEMINI_FUTBOL" if futbol else "VOZ_GEMINI", VOZ_GEMINI_FUTBOL if futbol else VOZ_GEMINI_NORMAL)
        wav = mp3 + ".wav"
        motivo = "Gemini no devolvió audio"
        try:
            clave = [x for x in (os.getenv("FRASE_CLAVE") or "").lower().split() if x]      # palabras que deben oírse tal cual al comienzo
            for toma in range(1, 6 if clave else 4):
                try:
                    if not _gemini_tts(texto, voz_g, futbol, wav):
                        motivo = "Gemini no devolvió audio (cupo o saturación)"
                        break                                    # ya reintentó muchas veces: otra toma no ayuda
                    dur = _recortar_y_ajustar(wav, mp3)
                    recorto, dur = _quitar_preambulo(texto, mp3)
                    if recorto:
                        EVENTOS.append(f"la voz leyó las indicaciones de estilo en voz alta; recorté esa parte del audio (toma {toma}).")
                    ok, motivo, rec = _verificar(texto, mp3)
                    if ok and clave and rec:
                        import alineacion
                        inicio = [alineacion._norm(w[0]) for w in rec[:12]]
                        faltan = [c for c in clave if alineacion._norm(c) not in inicio]
                        if faltan:
                            ok, motivo = False, f"al comienzo no se oye bien «{' '.join(faltan)}»"
                    if ok:
                        print(f"   voz Gemini ({voz_g}) {dur:.1f}s, revisada" + (f" (toma {toma})" if toma > 1 else ""))
                        al = None
                        try:
                            import alineacion
                            al = alineacion.alinear(texto, rec, dur) if rec else None
                        except Exception as e:
                            print("   ! sincronización:", type(e).__name__, e)
                        if al:
                            print(f"   subtítulos sincronizados con la voz ({len(rec)} palabras reconocidas)")
                            return al, dur
                        return _sincronizar(texto, mp3, dur), dur
                    print(f"   ! toma {toma} descartada: {motivo}")
                    EVENTOS.append(f"la toma {toma} de la voz salió mal ({motivo}); repetí el audio.")
                except VozNoDisponible:
                    raise
                except Exception as e:
                    motivo = f"{type(e).__name__}: {str(e)[:100]}"
                    print("   ! falló la voz Gemini:", motivo)
            if os.getenv("VOZ_RESPALDO") != "1":
                raise VozNoDisponible(motivo)
        finally:
            if os.path.exists(wav):
                os.remove(wav)
    print("   usando voz de respaldo (edge-tts)")
    return _edge_completo(texto, futbol, mp3)


# ---------------------------------------------------------------- parche de una frase sobre una voz ya aprobada
def parchar(base, vieja, nueva, futbol, mp3, contexto=""):
    """Toma la voz de un video ya aprobado (`base`: audio del mp4) y cambia SOLO la oración donde dice `vieja`
    por `nueva` (voz nueva de Gemini, mismo estilo). El resto del audio es el original, intacto.
    Devuelve (guion, palabras con tiempos, duración)."""
    import alineacion
    import ia
    rec = alineacion.reconocer(base)
    if not rec:
        raise RuntimeError("no pude reconocer el audio base")
    nz = alineacion._norm
    pal = [nz(w[0]) for w in rec]
    ref = [nz(x) for x in vieja.split()] or ["millones"]
    idx = None
    for cand in (ref, ["12", "millones"], ["millones"]):
        for i in range(len(pal) - len(cand) + 1):
            if pal[i:i + len(cand)] == cand and rec[i][1] < rec[-1][2] * 0.6:
                idx, n_ref = i, len(cand)
                break
        if idx is not None:
            break
    if idx is None:
        raise RuntimeError(f"no encontré «{vieja}» al comienzo del audio: " + " ".join(w[0] for w in rec[:25]))
    fin_oracion = lambda w: w[0].rstrip("»\"')").endswith((".", "?", "!"))
    a = idx
    while a > 0 and not fin_oracion(rec[a - 1]):
        a -= 1
    b = idx + n_ref - 1
    while b < len(rec) - 1 and not fin_oracion(rec[b]):
        b += 1
    old_s = " ".join(w[0] for w in rec[a:b + 1])
    new_s = " ".join(w[0] for w in rec[a:idx]) + " " + nueva + " " + " ".join(w[0] for w in rec[idx + n_ref:b + 1])
    new_s = re.sub(r"\s+", " ", new_s).strip()
    resto = rec[b + 1:]
    print(f"   oración original: {old_s}\n   oración nueva:    {new_s}")
    # --- voz nueva SOLO para esa oración (hasta 3 tomas revisadas)
    voz_g = os.getenv("VOZ_FORZADA") or os.getenv("VOZ_GEMINI_FUTBOL" if futbol else "VOZ_GEMINI", VOZ_GEMINI_FUTBOL if futbol else VOZ_GEMINI_NORMAL)
    wav, frag = mp3 + ".frag.wav", mp3 + ".frag.mp3"
    for toma in range(1, 4):
        if not _gemini_tts(new_s, voz_g, futbol, wav):
            raise VozNoDisponible("Gemini no devolvió la oración corregida")
        _recortar_y_ajustar(wav, frag)
        ok, motivo, _ = _verificar(new_s, frag)
        if ok:
            break
        print(f"   ! toma {toma} de la oración descartada: {motivo}")
    else:
        raise VozNoDisponible("la oración corregida no salió bien en 3 tomas")
    # --- resto del audio original: desde la siguiente palabra hasta el final de la voz (antes del sonido del cierre)
    if resto:
        t_ini = max(0.0, resto[0][1] - 0.05)
        t_fin = rec[-1][2] + 0.35
        _ffmpeg(["-i", base, "-ss", f"{t_ini:.3f}", "-to", f"{t_fin:.3f}", "-af", f"afade=t=out:st={t_fin - t_ini - 0.12:.3f}:d=0.12",
                 "-ar", "24000", "-ac", "1", wav + ".resto.wav"])
        _ffmpeg(["-i", frag, "-ar", "24000", "-ac", "1", wav + ".frag24.wav"])
        _ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "0.15", wav + ".gap.wav"])
        lista = mp3 + ".lista.txt"
        with open(lista, "w") as f:
            for p in (wav + ".frag24.wav", wav + ".gap.wav", wav + ".resto.wav"):
                f.write(f"file '{p}'\n")
        _ffmpeg(["-f", "concat", "-safe", "0", "-i", lista, "-c:a", "libmp3lame", "-b:a", "160k", mp3])
    else:
        os.replace(frag, mp3)
    dur = duracion(mp3)
    # --- guion completo (con ortografía de nombres revisada contra la nota) para los subtítulos
    crudo = " ".join(x for x in (new_s, " ".join(w[0] for w in resto)) if x)
    guion = crudo
    try:
        r = ia._gemini(f"""Este es el texto de un video de noticias (transcripción automática). Corregí SOLO la ortografía de nombres propios,
apellidos, lugares y cifras usando el contexto de la nota. No cambies, quites ni agregues palabras; no reescribas nada; conservá la puntuación.
Si la transcripción tiene «{nueva}», dejalo tal cual.

CONTEXTO DE LA NOTA:
{contexto[:2500]}

TEXTO:
{crudo}

Respondé SOLO JSON: {{"texto": "..."}}""")
        t = (r.get("texto") or "").strip()
        if t and 0.9 <= len(t.split()) / max(1, len(crudo.split())) <= 1.1:
            guion = t
    except Exception as e:
        print("   ! revisión de nombres del guion:", e)
    palabras = _sincronizar(guion, mp3, dur)
    for extra in (wav, frag, wav + ".resto.wav", wav + ".frag24.wav", wav + ".gap.wav", mp3 + ".lista.txt"):
        if os.path.exists(extra):
            os.remove(extra)
    return guion, palabras, dur
