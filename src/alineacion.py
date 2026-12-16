"""Sincroniza los subtítulos con la voz real: reconoce el audio (faster-whisper, con tiempos por palabra) y los
alinea con las palabras del guion, así el texto mostrado es el guion corregido y el tiempo es el de la voz."""
import difflib
import re
import unicodedata


def _norm(w):
    w = unicodedata.normalize("NFD", w.lower())
    w = "".join(c for c in w if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9ñ]", "", w)


def reconocer(mp3, modelo="small"):
    """Devuelve [(palabra, inicio, fin)] reconocidas en el audio, o None si no se pudo."""
    try:
        import subprocess

        import numpy as np
        from faster_whisper import WhisperModel
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", mp3, "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                             capture_output=True, check=True).stdout
        audio = np.frombuffer(raw, dtype=np.float32)      # se pasa decodificado: evita depender de PyAV
        m = WhisperModel(modelo, device="cpu", compute_type="int8")
        segs, _ = m.transcribe(audio, language="es", word_timestamps=True, vad_filter=False, beam_size=1)
        return [(w.word.strip(), float(w.start), float(w.end)) for s in segs for w in (s.words or [])]
    except Exception as e:
        print("   ! no pude reconocer el audio para sincronizar:", type(e).__name__, str(e)[:150])
        return None


def alinear(guion, reconocidas, dur):
    """Palabras del guion con los tiempos de la voz. Las que el reconocedor no tomó se interpolan."""
    ws = guion.split()
    if not ws or not reconocidas:
        return None
    a = [_norm(w) for w in ws]
    b = [_norm(w[0]) for w in reconocidas]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    ini = [None] * len(ws)
    fin = [None] * len(ws)
    for i, j, n in sm.get_matching_blocks():
        for k in range(n):
            ini[i + k], fin[i + k] = reconocidas[j + k][1], reconocidas[j + k][2]
    # emparejamientos "parecidos" dentro de bloques reemplazados (misma cantidad de palabras)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "replace" and (i2 - i1) == (j2 - j1):
            for k in range(i2 - i1):
                ini[i1 + k], fin[i1 + k] = reconocidas[j1 + k][1], reconocidas[j1 + k][2]
    if sum(x is not None for x in ini) < 0.5 * len(ws):
        return None                                   # demasiado distinto: mejor la estimación
    # interpolar huecos
    n = len(ws)
    i = 0
    while i < n:
        if ini[i] is not None:
            i += 1
            continue
        j = i
        while j < n and ini[j] is None:
            j += 1
        t0 = fin[i - 1] if i > 0 else 0.05
        t1 = ini[j] if j < n else dur
        pesos = [len(ws[k]) + 2 for k in range(i, j)]
        tot = sum(pesos)
        t = t0
        for k, p in zip(range(i, j), pesos):
            d = max(0.05, (t1 - t0)) * p / tot
            ini[k], fin[k] = t, t + d * 0.9
            t += d
        i = j
    out = []
    for k, w in enumerate(ws):
        s = max(0.0, ini[k])
        e = max(s + 0.08, fin[k])
        if out and s < out[-1][1]:
            s = out[-1][1]
            e = max(e, s + 0.08)
        out.append((w, s, e))
    return out
