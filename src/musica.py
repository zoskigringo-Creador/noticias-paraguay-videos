"""Música de fondo sintetizada por código (sin derechos, sin costo, sin IA): estilos 'suspenso' y 'alegre'. Se mezcla bajita debajo de la voz."""
import subprocess
import wave

import numpy as np

SR = 44100


def _guardar(ruta, x):
    x = x / max(1e-6, np.abs(x).max()) * 0.9
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def suspenso(ruta, dur):
    """Drone grave y oscuro (La menor con segunda menor disonante), latido lento y notas agudas sueltas con eco."""
    n = int(SR * dur)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for fr, amp in ((55.0, 0.30), (82.4, 0.18), (110.0, 0.14), (58.3, 0.10)):       # La1, Mi2, La2 y un Sib1 que roza (tensión)
        lento = 0.7 + 0.3 * np.sin(2 * np.pi * (0.07 + fr / 2000) * t)
        out += amp * lento * (np.sin(2 * np.pi * fr * t) + 0.3 * np.sin(2 * np.pi * fr * 2.01 * t))
    # latido grave (dos golpes cada ~1,6 s)
    for k in range(int(dur / 1.6) + 1):
        for off in (0.0, 0.32):
            a = int((k * 1.6 + off) * SR)
            if a >= n:
                continue
            m = min(n, a + int(0.35 * SR))
            te = np.arange(m - a) / SR
            out[a:m] += 0.55 * np.exp(-te * 11) * np.sin(2 * np.pi * (48 - 14 * te) * te * 2)
    # notas agudas esporádicas (campana fría) con eco
    rnd = np.random.RandomState(7)
    notas = [880.0, 987.8, 1174.7, 1318.5, 1046.5]
    paso = 2.4
    for k in range(int(dur / paso)):
        a = int((k * paso + rnd.uniform(0.2, 1.4)) * SR)
        if a >= n:
            continue
        m = min(n, a + int(1.6 * SR))
        te = np.arange(m - a) / SR
        out[a:m] += 0.07 * np.exp(-te * 2.6) * np.sin(2 * np.pi * rnd.choice(notas) * te)
    d = int(0.45 * SR)
    eco = np.zeros(n); eco[d:] = out[:-d] * 0.4
    out = out + eco
    out *= np.minimum(1, t / 1.5) * np.minimum(1, (dur - t) / 2.5)
    _guardar(ruta, out)


ESTILOS = {"suspenso": suspenso}


def mezclar(video, estilo, tmp, volumen=0.28):
    """Mezcla la música debajo de la voz del video (se reescribe el mismo archivo, el video no se re-codifica)."""
    import os
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                               capture_output=True, text=True).stdout.strip() or 0)
    wav = os.path.join(tmp, "musica.wav")
    ESTILOS[estilo](wav, dur)
    sal = video + ".mus.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", wav,
                    "-filter_complex", f"[1:a]volume={volumen}[m];[0:a][m]amix=inputs=2:normalize=0:duration=first[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", sal], check=True)
    os.replace(sal, video)
