"""Video de fin de año 2026→2027 (agradecimiento): fondos festivos dibujados con código + voz del canal + subtítulos + cierre con el logo."""
import math, os, random, shutil, sys, tempfile, json

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "src"))
import render, telegram, voz     # noqa: E402

W, H = 1080, 1920
FUENTE = os.path.join(RAIZ, "assets", "fonts", "Poppins-Bold.ttf")
ORO, BLANCO, ROJO, VERDE = (255, 212, 0), (255, 255, 255), (214, 40, 57), (22, 120, 62)

GUION = ("¡Gracias por este 2026, Paraguay! Gracias a los que nos acompañan desde el primer día, y gracias a los que llegaron hace poco. "
         "Ustedes hacen que este canal crezca. El año que viene vamos con todo: va a haber mucho contenido nuevo. "
         "Esta noche, cuídense, cuiden a sus animales y a sus seres queridos. Por favor, no hagan disparos al aire: una bala perdida puede cambiarlo todo. "
         "Cuidémonos entre nosotros. De parte de Ñandú Noticias: ¡feliz 2027! Y seguinos, que vamos por más.")


def f(t):
    return ImageFont.truetype(FUENTE, t)


def fondo(c1, c2, semilla):
    """Degradado vertical + nieve (círculos suaves) + luces de colores colgando arriba."""
    y = np.linspace(0, 1, H)[:, None, None]
    a, b = np.array(c1, np.float32), np.array(c2, np.float32)
    base = (a * (1 - y) + b * y) * np.ones((1, W, 1), np.float32)
    # viñeta
    xx, yy = np.meshgrid(np.linspace(-1, 1, W), np.linspace(-1, 1, H))
    base *= (1 - 0.28 * (xx ** 2 + yy ** 2))[..., None]
    img = np.clip(base, 0, 255).astype(np.uint8)
    nieve = np.zeros((H, W), np.uint8)
    rnd = random.Random(semilla)
    for _ in range(170):
        x, y0, r = rnd.randrange(W), rnd.randrange(H), rnd.choice([3, 3, 4, 5, 7, 10])
        cv2.circle(nieve, (x, y0), r, rnd.randint(110, 255), -1, cv2.LINE_AA)
    nieve = cv2.GaussianBlur(nieve, (0, 0), 1.6)
    img = np.clip(img.astype(np.int16) + nieve[..., None] * 0.9, 0, 255).astype(np.uint8)
    im = Image.fromarray(img)
    d = ImageDraw.Draw(im, "RGBA")
    # luces: cable en curva con bombillas de colores
    cols = [(255, 70, 70), (255, 212, 0), (80, 200, 120), (90, 160, 255)]
    pts = []
    for i in range(0, W + 1, 6):
        pts.append((i, 250 + 55 * math.sin(i / W * math.pi * 3 + semilla)))
    d.line(pts, fill=(20, 20, 20, 255), width=4)
    for k, i in enumerate(range(30, W, 90)):
        yb = 250 + 55 * math.sin(i / W * math.pi * 3 + semilla)
        c = cols[k % 4]
        d.ellipse((i - 34, yb - 14, i + 34, yb + 54), fill=c + (50,))
        d.ellipse((i - 15, yb + 2, i + 15, yb + 38), fill=c + (255,))
        d.rectangle((i - 7, yb - 8, i + 7, yb + 4), fill=(30, 30, 30, 255))
    return im


def texto(im, lineas, y0, tam, colores=None, sombra=True):
    d = ImageDraw.Draw(im, "RGBA")
    y = y0
    for k, ln in enumerate(lineas):
        t = tam[k] if isinstance(tam, (list, tuple)) else tam
        ft = f(t)
        w = d.textlength(ln, font=ft)
        col = (colores[k] if colores else BLANCO)
        if sombra:
            d.text(((W - w) / 2 + 5, y + 7), ln, font=ft, fill=(0, 0, 0, 170))
        d.text(((W - w) / 2, y), ln, font=ft, fill=col, stroke_width=0)
        y += int(t * 1.28)
    return y


def arbol(im, cx, cy, esc=1.0):
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle((cx - 34 * esc, cy + 250 * esc, cx + 34 * esc, cy + 320 * esc), fill=(104, 62, 28, 255))
    for k, (ancho, alto, dy) in enumerate([(330, 200, 60), (270, 190, -60), (200, 170, -170)]):
        top = cy + dy * esc
        d.polygon([(cx, top - 20 * esc), (cx - ancho * esc / 2, top + alto * esc), (cx + ancho * esc / 2, top + alto * esc)],
                  fill=(20 + 14 * k, 140 + 12 * k, 70 + 8 * k, 255))
    # estrella
    pts = []
    for i in range(10):
        r = (46 if i % 2 == 0 else 20) * esc
        ang = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + r * math.cos(ang), cy - 215 * esc + r * math.sin(ang)))
    d.polygon(pts, fill=ORO + (255,))
    rnd = random.Random(7)
    cols = [(255, 70, 70), (255, 212, 0), (90, 160, 255), (255, 255, 255)]
    for _ in range(14):
        dy = rnd.uniform(-150, 130)
        lim = 40 + (dy + 170) * 0.42
        x = cx + rnd.uniform(-lim, lim) * esc
        d.ellipse((x - 14 * esc, cy + dy * esc - 14 * esc, x + 14 * esc, cy + dy * esc + 14 * esc), fill=rnd.choice(cols) + (255,))


def corazon(d, cx, cy, s, col):
    pts = []
    for t in np.linspace(0, 2 * math.pi, 90):
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * s, cy - y * s))
    d.polygon(pts, fill=col)


def tricolor(im, y, ancho=520):
    d = ImageDraw.Draw(im, "RGBA")
    x0 = (W - ancho) // 2
    h = 16
    d.rectangle((x0, y, x0 + ancho, y + h), fill=(213, 43, 30, 255))
    d.rectangle((x0, y + h, x0 + ancho, y + 2 * h), fill=(255, 255, 255, 255))
    d.rectangle((x0, y + 2 * h, x0 + ancho, y + 3 * h), fill=(0, 56, 168, 255))


def estrellas(im, cx, cy, n, semilla, rmax=420):
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(semilla)
    cols = [(255, 212, 0), (255, 255, 255), (255, 120, 80), (120, 190, 255)]
    for _ in range(n):
        a = rnd.uniform(0, 2 * math.pi); r = rnd.uniform(60, rmax)
        x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        c = rnd.choice(cols); t = rnd.choice([6, 9, 12])
        d.ellipse((x - t * 2, y - t * 2, x + t * 2, y + t * 2), fill=c + (40,))
        d.ellipse((x - t, y - t, x + t, y + t), fill=c + (255,))
        d.line((x - t * 3, y, x + t * 3, y), fill=c + (160,), width=3)
        d.line((x, y - t * 3, x, y + t * 3), fill=c + (160,), width=3)


def diapositivas(carpeta):
    rutas = []
    def guardar(im, n):
        r = os.path.join(carpeta, f"an{n}.jpg")
        im.convert("RGB").save(r, quality=95)
        json.dump({"zmax": 1.07, "obj": []}, open(os.path.splitext(r)[0] + ".cam.json", "w"))
        rutas.append(r)
    im = fondo((10, 20, 70), (3, 6, 28), 11); estrellas(im, W // 2, 700, 26, 1)
    texto(im, ["¡GRACIAS", "A TODOS!"], 960, 135, [BLANCO, ORO]); guardar(im, 1)
    im = fondo((120, 18, 36), (34, 6, 16), 12)
    d = ImageDraw.Draw(im, "RGBA"); corazon(d, W // 2, 620, 15, ROJO + (255,))
    texto(im, ["A LOS FIELES", "Y A LOS NUEVOS"], 790, 100, [ORO, BLANCO]); guardar(im, 2)
    im = fondo((10, 40, 84), (4, 12, 36), 13); estrellas(im, W // 2, 760, 30, 2, 480)
    texto(im, ["EN 2027", "VAMOS CON", "TODO"], 560, 150, [BLANCO, ORO, BLANCO]); guardar(im, 3)
    im = fondo((8, 52, 36), (4, 20, 18), 14)
    texto(im, ["NUEVO", "CONTENIDO"], 640, 150, [ORO, BLANCO]); guardar(im, 4)
    im = fondo((120, 18, 36), (34, 6, 16), 15)
    d = ImageDraw.Draw(im, "RGBA")
    for k, cx in enumerate([300, 540, 780]):
        corazon(d, cx, 520, 8, [ROJO, ORO, (255, 255, 255)][k] + (255,))
    texto(im, ["CUÍDENSE Y", "CUIDEN A SUS", "ANIMALES Y", "SERES QUERIDOS"], 680, 100, [BLANCO, ORO, BLANCO, ORO]); guardar(im, 5)
    im = fondo((10, 20, 70), (3, 6, 28), 16)
    texto(im, ["NO HAGAN", "DISPAROS", "AL AIRE"], 540, 150, [BLANCO, ROJO, BLANCO]); guardar(im, 6)
    im = fondo((10, 40, 84), (4, 12, 36), 17); estrellas(im, W // 2, 700, 34, 3, 500)
    texto(im, ["¡FELIZ", "2027!"], 880, 170, [ORO, BLANCO]); tricolor(im, 1400); guardar(im, 7)
    return rutas


def musica(ruta, dur):
    """Música original sintetizada (sin derechos): pad cálido + arpegio suave sobre Do-Sol-Lam-Fa, con eco y fade."""
    sr = 44100
    n = int(sr * dur)
    t = np.arange(n) / sr
    acordes = [(261.63, 329.63, 392.0), (196.0, 246.94, 392.0), (220.0, 261.63, 329.63), (174.61, 220.0, 261.63)]
    comp = 60 / 84 * 4                      # 84 bpm, un compás por acorde
    out = np.zeros(n)
    for i in range(int(dur / comp) + 1):
        a, b = int(i * comp * sr), min(n, int((i + 1) * comp * sr))
        if a >= n:
            break
        tt = t[a:b] - t[a]
        env = np.minimum(1, tt / 0.6) * np.minimum(1, (comp - tt) / 0.5)
        for fr in acordes[i % 4]:
            out[a:b] += 0.11 * env * (np.sin(2 * np.pi * fr * tt) + 0.4 * np.sin(2 * np.pi * fr * 2.003 * tt))
        out[a:b] += 0.12 * env * np.sin(2 * np.pi * (acordes[i % 4][0] / 2) * tt)
        paso = comp / 8
        for k in range(8):                   # arpegio tipo campanita
            fr = acordes[i % 4][[0, 1, 2, 1][k % 4]] * 2
            s0 = a + int(k * paso * sr); s1 = min(b, s0 + int(0.5 * sr))
            if s1 <= s0:
                continue
            te = np.arange(s1 - s0) / sr
            out[s0:s1] += 0.10 * np.exp(-te * 6) * np.sin(2 * np.pi * fr * te)
    eco = np.zeros(n); d = int(0.375 * sr)
    eco[d:] = out[:-d] * 0.35
    out = out + eco
    out *= np.minimum(1, t / 2.0) * np.minimum(1, (dur - t) / 3.0)
    out = out / max(1e-6, np.abs(out).max()) * 0.9
    import wave
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((out * 32767).astype(np.int16).tobytes())


def main():
    tmp = tempfile.mkdtemp()
    try:
        palabras, dur = voz.sintetizar(GUION, False, os.path.join(tmp, "voz.mp3"))
        print(f"   voz: {dur:.1f}s")
        fotos = diapositivas(tmp)
        os.makedirs(os.path.join(RAIZ, "salida"), exist_ok=True)
        base = os.path.join(tmp, "base.mp4")
        render.render(os.path.join(tmp, "voz.mp3"), palabras, fotos, "", base, os.path.join(tmp, "w"),
                      marca_agua=True, outro=os.path.join(RAIZ, "assets", "outro.mp4"))
        total = render.duracion(base)
        musica(os.path.join(tmp, "musica.wav"), total)
        out = os.path.join(RAIZ, "salida", "fin_de_ano.mp4")
        import subprocess
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", base, "-i", os.path.join(tmp, "musica.wav"),
                        "-filter_complex", "[1:a]volume=0.30[m];[0:a][m]amix=inputs=2:normalize=0:duration=first[a]",
                        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", out], check=True)
        print(f"   video listo: {out} ({render.duracion(out):.1f}s)")
        portada = os.path.join(RAIZ, "salida", "fin_de_ano_portada.jpg")
        shutil.copy(fotos[-1], portada)      # portada: "¡FELIZ 2027!"
        desc = "¡Gracias a todos! En 2027 vamos con todo. Cuídense y no hagan disparos al aire. ¡Feliz año nuevo, Paraguay!"
        tags = ["#Paraguay", "#FelizAñoNuevo", "#2027", "#ÑandúNoticias", "#Gracias", "#NoticiasParaguay"]
        telegram.enviar_video(out, "¡Feliz 2027!", desc, tags, "", "", portada,
                              desc + "\n" + " ".join(tags[:5]), desc + "\n\n" + " ".join(tags))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--fotos":
        os.makedirs("/tmp/an", exist_ok=True)
        print(diapositivas("/tmp/an"))
    else:
        main()
