"""Portada 1080x1920 por video: la foto de la noticia con un titular grande que engancha + marca del canal."""
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUENTE = os.path.join(RAIZ, "assets", "fonts", "Poppins-Bold.ttf")
W, H = 1080, 1920
AMARILLO, BLANCO, NEGRO = (255, 212, 0), (255, 255, 255), (14, 14, 16)


def _f(t):
    return ImageFont.truetype(FUENTE, t)


def _lineas(d, texto, fuente, ancho):
    out, act = [], ""
    for p in texto.split():
        prueba = (act + " " + p).strip()
        if d.textlength(prueba, font=fuente) <= ancho or not act:
            act = prueba
        else:
            out.append(act)
            act = p
    if act:
        out.append(act)
    return out


def crear(foto, titular, salida):
    """`foto`: ruta de una foto ya compuesta en vertical (final*.jpg). El titular lleva la última palabra clave en amarillo."""
    base = Image.open(foto).convert("RGB")
    base = ImageOps.fit(base, (W, H), Image.LANCZOS)
    # sombra de abajo para que el titular se lea
    sombra = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    px = sombra.load()
    for y in range(int(H * 0.38), H):
        a = min(235, int(255 * max(0.0, (y - H * 0.38) / (H * 0.62)) ** 1.25))
        for x in range(W):
            px[x, y] = (0, 0, 0, a)
    base = Image.alpha_composite(base.convert("RGBA"), sombra)
    d = ImageDraw.Draw(base)
    texto = titular.upper().strip()
    tam = 128
    while True:
        f = _f(tam)
        lin = _lineas(d, texto, f, 940)
        if len(lin) <= 4 or tam <= 78:
            break
        tam -= 6
    paso = int(tam * 1.12)
    y0 = 1500 - len(lin) * paso + 120
    n_amarillas = 2 if len(lin) >= 3 else 1          # las últimas líneas en amarillo (es lo que más se lee)
    for i, ln in enumerate(lin):
        color = AMARILLO if i >= len(lin) - n_amarillas else BLANCO
        x = 70
        d.text((x + 5, y0 + i * paso + 6), ln, font=f, fill=(0, 0, 0, 200))
        d.text((x, y0 + i * paso), ln, font=f, fill=color)
    # marca del canal
    nm = _f(40)
    d.rectangle((70, 1700, 70 + 14, 1700 + 52), fill=AMARILLO)
    d.text((96, 1696), "Ñandú Noticias", font=nm, fill=BLANCO)
    base.convert("RGB").save(salida, quality=95, subsampling=0)
    return salida
