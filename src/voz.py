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

_TTS_MODELOS = []
_TTS_MALOS = set()
_ULTIMA = [0.0]      # momento de la última llamada de voz: el cupo gratis permite pocas por minuto

ESTILO = ("Leé este texto como un locutor joven de redes sociales de Paraguay: voz natural, cálida y cercana, "
          "con energía y ritmo ágil, pausas cortas en las comas y puntos, entonación que cambia (nada monótono ni robótico), "
          "y un poco más de emoción en el gancho inicial y en la pregunta final. "
          "No leas estas indicaciones en voz alta: empezá directamente con la primera palabra de la transcripción.\n\nTRANSCRIPCIÓN:\n")
ESTILO_FUTBOL = ("Leé este texto como un relator de fútbol paraguayo joven, entusiasta, con pasión y ritmo, "
                 "pero natural y sin gritar de más; la entonación sube en las jugadas y los resultados. "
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
    prompt = (ESTILO_FUTBOL if futbol else ESTILO) + texto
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
    _ffmpeg(["-i", limpio, "-af", "adelay=250:all=1,loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "libmp3lame", "-b:a", "160k", mp3])   # 0,25 s de aire antes de la primera palabra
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
        corta_ini = t0 > 1.0
        corta_fin = fin is not None and dur - fin > 2.0
        if not (corta_ini or corta_fin):
            return False, dur
        args = ["-i", mp3]
        if corta_ini:
            args += ["-ss", f"{max(0.0, t0 - 0.2):.2f}"]
        if corta_fin:
            args += ["-to", f"{fin + 0.5:.2f}"]
        tmp = mp3 + ".tmp.mp3"
        _ffmpeg(args + ["-af", "adelay=250:all=1", "-c:a", "libmp3lame", "-b:a", "160k", tmp])
        os.replace(tmp, mp3)
        print(f"   ! la voz leyó indicaciones de estilo: recorté {t0:.1f}s al inicio" + (f" y {dur - fin:.1f}s al final" if corta_fin else ""))
        return True, duracion(mp3)
    except Exception as e:
        print("   ! no pude revisar el preámbulo:", type(e).__name__, str(e)[:120])
        return False, duracion(mp3)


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
    """Genera el audio en `mp3`. Devuelve (palabras con tiempos, duración)."""
    if os.getenv("GEMINI_API_KEY") and os.getenv("VOZ_MOTOR", "gemini") != "edge":
        voz_g = os.getenv("VOZ_GEMINI_FUTBOL" if futbol else "VOZ_GEMINI", VOZ_GEMINI_FUTBOL if futbol else VOZ_GEMINI_NORMAL)
        wav = mp3 + ".wav"
        try:
            if _gemini_tts(texto, voz_g, futbol, wav):
                dur = _recortar_y_ajustar(wav, mp3)
                _, dur = _quitar_preambulo(texto, mp3)
                esperado = len(texto.split()) / 2.8
                if dur > esperado * 1.6 + 4 and not os.getenv("_VOZ_REINTENTO"):   # sigue demasiado largo: otra toma
                    print(f"   ! audio sospechoso ({dur:.1f}s para ~{esperado:.0f}s esperados), repito la toma")
                    os.environ["_VOZ_REINTENTO"] = "1"
                    try:
                        if _gemini_tts(texto, voz_g, futbol, wav):
                            dur = _recortar_y_ajustar(wav, mp3)
                            _, dur = _quitar_preambulo(texto, mp3)
                    finally:
                        os.environ.pop("_VOZ_REINTENTO", None)
                print(f"   voz Gemini ({voz_g}) {dur:.1f}s")
                return _sincronizar(texto, mp3, dur), dur
        except Exception as e:
            print("   ! falló la voz Gemini, uso la de respaldo:", e)
        finally:
            if os.path.exists(wav):
                os.remove(wav)
    print("   usando voz de respaldo (edge-tts)")
    return _edge_completo(texto, futbol, mp3)
