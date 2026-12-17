"""Cierre animado (2,4 s, 1080x1920) con el MISMO ñandú del perfil: aro que se dibuja, ñandú que aterriza, brillo y nombre.
Usa el SVG real de la marca (assets/logo_perfil.svg + marca.py), no un modelo 3D aparte. Escribe assets/outro.mp4."""
import math, os, subprocess, sys
import cv2, numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, "/home/claude/marca")
from marca import marca, AM, NE            # silueta del ñandú del perfil
W, H, FPS, N = 1080, 1920, 30, 72
CX, CY, LADO = 540, 760, 820               # centro y tamaño del bloque aro+ñandú
tmp = "/tmp/outro_logo"; os.makedirs(tmp, exist_ok=True)

def rsvg(svg, png, w, h):
    open(f"{tmp}/x.svg", "w").write(svg)
    subprocess.run(["rsvg-convert", "-w", str(w), "-h", str(h), "-o", png, f"{tmp}/x.svg"], check=True)
    return cv2.imread(png, cv2.IMREAD_UNCHANGED)

V = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" width="1000" height="1000">'
ring = rsvg(V + f'<circle cx="500" cy="500" r="470" fill="none" stroke="{AM}" stroke-width="14"/></svg>', f"{tmp}/ring.png", LADO, LADO)
bird = rsvg(V + f'<g transform="translate(500 450) scale(.74) translate(-500 -520)">{marca()}</g></svg>', f"{tmp}/bird.png", LADO, LADO)
def texto(t, size, color, ls, w=1000, h=170):
    return rsvg(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}"><text x="{w/2}" y="{h*0.72}" font-family="Poppins" font-weight="700" font-size="{size}" fill="{color}" text-anchor="middle" letter-spacing="{ls}">{t}</text></svg>', f"{tmp}/t.png", w, h)
t1 = texto("ÑANDÚ", 150, "#FFFFFF", 8)
t2 = texto("NOTICIAS", 78, AM, 18, h=120)

def sua(u): u = min(1, max(0, u)); return u * u * (3 - 2 * u)
def pop(u):                                     # aterriza con un pequeño rebote
    u = min(1, max(0, u)); return 1 + 0.10 * math.sin(u * math.pi) * (1 - u) * 3 if u < 1 else 1.0

# fondo con viñeta suave
yy, xx = np.mgrid[0:H, 0:W]
d = np.sqrt(((xx - CX) / 900) ** 2 + ((yy - 900) / 1100) ** 2)
fondo = np.zeros((H, W, 3), np.float32)
base = np.array([0x0E, 0x0E, 0x10], np.float32)[::-1]; centro = np.array([0x1C, 0x1C, 0x20], np.float32)[::-1]
fondo[:] = base + (centro - base) * np.clip(1 - d, 0, 1)[..., None] ** 1.5

def pegar(lienzo, capa, x, y, alfa=1.0, esc=1.0, mascara=None):
    """Composita una capa BGRA centrada en (x, y) con escala y opacidad."""
    if esc != 1.0:
        capa = cv2.resize(capa, None, fx=esc, fy=esc, interpolation=cv2.INTER_AREA if esc < 1 else cv2.INTER_CUBIC)
    h, w = capa.shape[:2]
    x0, y0 = int(round(x - w / 2)), int(round(y - h / 2))
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if xa >= xb or ya >= yb: return
    c = capa[ya - y0:yb - y0, xa - x0:xb - x0]
    a = c[..., 3:4].astype(np.float32) / 255 * alfa
    if mascara is not None:
        a = a * mascara[ya - y0:yb - y0, xa - x0:xb - x0, None]
    lienzo[ya:yb, xa:xb] = lienzo[ya:yb, xa:xb] * (1 - a) + c[..., :3].astype(np.float32) * a

p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS),
                      "-i", "-", "-c:v", "libx264", "-crf", "14", "-preset", "slow", "-pix_fmt", "yuv420p",
                      "-colorspace", "bt709", os.path.join(RAIZ, "assets", "outro.mp4")], stdin=subprocess.PIPE)
for f in range(N):
    t = f / FPS
    fr = fondo.copy()
    # 1) el aro se dibuja (0.05 - 0.95 s)
    ang = 360 * sua((t - 0.05) / 0.9)
    if ang > 0:
        m = np.zeros((LADO * 2, LADO * 2), np.uint8)
        cv2.ellipse(m, (LADO, LADO), (LADO, LADO), 0, -90, -90 + ang, 255, -1, cv2.LINE_AA)
        m = cv2.resize(m, (LADO, LADO), interpolation=cv2.INTER_AREA).astype(np.float32)[..., None] / 255
        pegar(fr, ring, CX, CY, mascara=m[..., 0])
    # 2) el ñandú aterriza en el golpe del sonido (0.80 - 1.30 s)
    u = (t - 0.80) / 0.5
    if u > 0:
        sube = (1 - sua(u)) * 70                                  # cae desde arriba
        al = sua(u * 1.6)
        pegar(fr, bird, CX, CY - sube, alfa=al, esc=pop(u) * (0.86 + 0.14 * sua(u)))
        # 3) brillo que cruza al ñandú (1.35 - 1.95 s)
        us = (t - 1.35) / 0.6
        if 0 <= us <= 1:
            gx = np.linspace(-0.4, 1.4, 1)[0]
            banda = np.zeros((LADO, LADO), np.float32)
            xs = np.arange(LADO)[None, :] + np.arange(LADO)[:, None] * 0.35        # banda inclinada
            pos = (-0.3 + 1.6 * us) * (LADO * 1.35)
            banda = np.exp(-((xs - pos) / (LADO * 0.07)) ** 2) * 0.75
            capa = bird.copy(); capa[..., :3] = 255
            pegar(fr, capa, CX, CY, alfa=1.0, mascara=banda.astype(np.float32))
    # 4) nombre y rótulo suben con fundido
    for capa, ytxt, t0 in ((t1, 1290, 1.25), (t2, 1425, 1.45)):
        uu = sua((t - t0) / 0.4)
        if uu > 0:
            pegar(fr, capa, CX, ytxt + (1 - uu) * 40, alfa=uu)
    p.stdin.write(np.clip(fr, 0, 255).astype(np.uint8).tobytes())
p.stdin.close(); p.wait()
print("outro listo")
