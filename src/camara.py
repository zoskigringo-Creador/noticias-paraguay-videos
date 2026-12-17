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
    """Detalles a mostrar (cx, cy, zoom en coordenadas del lienzo 1080x1920). Los deja escritos imagenes.py."""
    ruta = os.path.splitext(img)[0] + ".cam.json"
    try:
        return [tuple(t) for t in json.load(open(ruta))]
    except Exception:
        return []


def puntos_clave(objetivos, dur, semilla=0):
    """Lista de (t, cx, cy, z): abre, empuja al detalle, respira, otro detalle... y cierra suave."""
    n = max(2, int(round(dur / 3.8)) + 1)                       # un movimiento cada ~3,8 s
    objs = list(objetivos) or [(W / 2, H * 0.46, 1.18)]
    lado = -1 if semilla % 2 else 1
    pts = [(W / 2, H / 2, 1.0)]
    k = 0
    for i in range(1, n):
        if i == n - 1:
            pts.append((W / 2 - lado * 20, H / 2, 1.04))
        elif i % 2 == 1:                                          # empuje a un detalle
            cx, cy, z = objs[k % len(objs)]
            k += 1
            pts.append((cx, cy, min(ZOOM_MAX, z)))
        else:                                                     # respiro: más abierto, con leve deriva lateral
            pts.append((W / 2 + lado * 34, H * 0.48, 1.06))
            lado = -lado
    return [(dur * i / (len(pts) - 1), *_clamp(cx, cy, z), z) for i, (cx, cy, z) in enumerate(pts)]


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
    pts = puntos_clave(objetivos_de(img), dur, i)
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
