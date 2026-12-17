"""Cámara virtual sobre UNA foto: empuja hacia los detalles y vuelve a abrir, sin cortes ni foto repetida.

Una sola pasada por foto: la posición y el zoom se interpolan con suavizado entre puntos clave, y cada cuadro
se calcula con un único remuestreo (sin temblor). Así una sola foto puede sostener todo el video con movimiento
continuo, en lugar de repetirla con transiciones."""
import json
import math
import os
import subprocess

import cv2
import numpy as np

W, H, FPS = 1080, 1920, 30
ZOOM_MAX = 1.26        # más que esto, la foto se ve blanda


def _suave(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def _clamp(cx, cy, z):
    return (min(max(cx, W / (2 * z)), W - W / (2 * z)),
            min(max(cy, H / (2 * z)), H - H / (2 * z)))


def objetivos_de(img):
    """(zoom máximo, detalles) que dejó escritos imagenes.py. Zoom 1.0 = foto quieta y completa."""
    ruta = os.path.splitext(img)[0] + ".cam.json"
    try:
        d = json.load(open(ruta))
        return float(d.get("zmax", 1.0)), [tuple(t) for t in d.get("obj", [])]
    except Exception:
        return 1.0, []


def puntos_clave(zmax, objetivos, dur, semilla=0):
    """Movimiento lento y simple: un empuje suave (o apertura) cada ~9 s, nunca más de 0,011 de zoom por segundo.
    Con zmax 1.0 la foto no se mueve."""
    if zmax <= 1.001:
        return [(0.0, W / 2, H / 2, 1.0), (max(dur, 0.1), W / 2, H / 2, 1.0)]
    cx, cy, _ = (objetivos or [(W / 2, H * 0.46, zmax)])[0]
    z = min(zmax, 1.10)
    n = max(1, int(round(dur / 9.0)))
    pts = [(W / 2, H / 2, 1.0)]
    for i in range(n):
        if i % 2 == 0:       # empuje hacia el detalle principal
            pts.append((W / 2 + (cx - W / 2) * 0.5, H / 2 + (cy - H / 2) * 0.5, z))
        else:                # apertura suave
            pts.append((W / 2, H / 2, 1.0))
    return [(dur * i / (len(pts) - 1), *_clamp(a, b, c), c) for i, (a, b, c) in enumerate(pts)]


def _estado(pts, t):
    for a, b in zip(pts, pts[1:]):
        if t <= b[0] or b is pts[-1]:
            u = _suave((t - a[0]) / max(1e-6, b[0] - a[0]))
            return tuple(a[j] + (b[j] - a[j]) * u for j in (1, 2, 3))
    return pts[-1][1:]


def segmento(img, dur, salida, i=0):
    """Escribe el clip (sin audio) con la cámara sobre `img`. Mismo formato que el resto de los clips."""
    src = cv2.imread(img, cv2.IMREAD_COLOR)
    if src is None:
        raise RuntimeError(f"no pude leer {img}")
    if src.shape[1] != W or src.shape[0] != H:
        src = cv2.resize(src, (W, H), interpolation=cv2.INTER_LANCZOS4)
    frames = max(1, int(round(dur * FPS)))
    zmax, objs = objetivos_de(img)
    pts = puntos_clave(zmax, objs, dur, i)
    tmp = salida + ".part.mp4"
    p = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
         "-pix_fmt", "yuv420p", tmp],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in range(frames):
            cx, cy, z = _estado(pts, f / FPS)
            M = np.float32([[z, 0, -z * (cx - W / (2 * z))], [0, z, -z * (cy - H / (2 * z))]])
            fr = cv2.warpAffine(src, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
            p.stdin.write(fr.tobytes())
        p.stdin.close()
        err = p.stderr.read().decode()[-800:]
        if p.wait() != 0:
            raise RuntimeError("ffmpeg (cámara) falló: " + err)
    except BrokenPipeError:
        raise RuntimeError("ffmpeg (cámara) cerró la entrada: " + p.stderr.read().decode()[-800:])
    os.replace(tmp, salida)
    return salida
