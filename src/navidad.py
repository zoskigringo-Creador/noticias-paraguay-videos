"""Video especial de Navidad (agradecimiento a seguidores): fondos festivos dibujados con código + voz del canal + subtítulos + cierre con el logo."""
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

GUION = ("¡Feliz Navidad, Paraguay! Hoy queremos agradecerte de corazón. Gracias a cada persona que mira nuestros videos, "
         "que comenta, que comparte y que nos acompaña todos los días. Este canal nació para mantenerte informado, y crece gracias a vos. "
         "Que hoy la pases en paz, con salud y rodeado de los que más querés. De parte de Ñandú Noticias: ¡Feliz Navidad! "
         "Y seguinos, que en el nuevo año vamos por más.")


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


def diapositivas(carpeta):
    rutas = []
    def guardar(im, n):
        r = os.path.join(carpeta, f"nav{n}.jpg")
        im.convert("RGB").save(r, quality=95)
        json.dump({"zmax": 1.07, "obj": []}, open(os.path.splitext(r)[0] + ".cam.json", "w"))
        rutas.append(r)
    # 1: árbol + feliz navidad
    im = fondo((8, 52, 36), (4, 20, 18), 1)
    arbol(im, W // 2, 650, 1.1)
    texto(im, ["¡FELIZ", "NAVIDAD!"], 880, 135, [BLANCO, ORO])
    guardar(im, 1)
    # 2: gracias
    im = fondo((120, 18, 36), (34, 6, 16), 2)
    d = ImageDraw.Draw(im, "RGBA")
    corazon(d, W // 2, 620, 15, ROJO + (255,))
    texto(im, ["GRACIAS"], 760, 190, [ORO])
    texto(im, ["de corazón"], 990, 80, [BLANCO])
    guardar(im, 2)
    # 3: a cada uno
    im = fondo((10, 40, 84), (4, 12, 36), 3)
    texto(im, ["A CADA UNO", "DE USTEDES"], 560, 120, [BLANCO, ORO])
    d = ImageDraw.Draw(im, "RGBA")
    for k, cx in enumerate([300, 540, 780]):
        corazon(d, cx, 1060, 8, [ROJO, ORO, (255, 255, 255)][k] + (255,))
    guardar(im, 3)
    # 4: mirar, comentar, compartir
    im = fondo((8, 52, 36), (4, 20, 18), 4)
    texto(im, ["POR MIRAR,", "COMENTAR", "Y COMPARTIR"], 480, 118, [BLANCO, ORO, BLANCO])
    guardar(im, 4)
    # 5: paz salud familia
    im = fondo((120, 18, 36), (34, 6, 16), 5)
    texto(im, ["PAZ", "SALUD", "FAMILIA"], 460, 150, [BLANCO, ORO, BLANCO])
    guardar(im, 5)
    # 6: feliz navidad paraguay
    im = fondo((10, 40, 84), (4, 12, 36), 6)
    arbol(im, W // 2, 620, 0.9)
    texto(im, ["¡FELIZ NAVIDAD,", "PARAGUAY!"], 870, 96, [BLANCO, ORO])
    tricolor(im, 1125)
    guardar(im, 6)
    return rutas


def main():
    tmp = tempfile.mkdtemp()
    try:
        palabras, dur = voz.sintetizar(GUION, False, os.path.join(tmp, "voz.mp3"))
        print(f"   voz: {dur:.1f}s")
        fotos = diapositivas(tmp)
        os.makedirs(os.path.join(RAIZ, "salida"), exist_ok=True)
        out = os.path.join(RAIZ, "salida", "navidad.mp4")
        render.render(os.path.join(tmp, "voz.mp3"), palabras, fotos, "", out, os.path.join(tmp, "w"),
                      marca_agua=True, outro=os.path.join(RAIZ, "assets", "outro.mp4"))
        print(f"   video listo: {out} ({render.duracion(out):.1f}s)")
        portada = os.path.join(RAIZ, "salida", "navidad_portada.jpg")
        shutil.copy(fotos[0], portada)
        desc = "¡Feliz Navidad, Paraguay! Gracias por acompañarnos todos los días. ¿Con quién pasás hoy la Navidad? Contanos abajo."
        tags = ["#Paraguay", "#Navidad", "#FelizNavidad", "#ÑandúNoticias", "#Gracias", "#Familia", "#NoticiasParaguay"]
        telegram.enviar_video(out, "¡Feliz Navidad!", desc, tags, "", "", portada,
                              desc + "\n" + " ".join(tags[:5]), desc + "\n\n" + " ".join(tags))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--fotos":     # solo las diapositivas, para mirarlas
        os.makedirs("/tmp/nav", exist_ok=True)
        print(diapositivas("/tmp/nav"))
    else:
        main()
