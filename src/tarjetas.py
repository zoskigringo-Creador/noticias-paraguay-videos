"""Tarjeta de dato: chica, abajo a la izquierda, aparece justo cuando la voz dice la cifra y se va enseguida."""
import difflib
import os
import re
import unicodedata

from PIL import Image, ImageDraw, ImageFilter, ImageFont

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUENTE = os.path.join(RAIZ, "assets", "fonts", "Poppins-Bold.ttf")
AMARILLO, BLANCO = (255, 212, 0), (255, 255, 255)
X, Y = 44, 1385            # esquina inferior izquierda, justo debajo de los subtítulos
DURACION = 2.4


def _norm(w):
    w = unicodedata.normalize("NFD", w.lower())
    return re.sub(r"[^a-z0-9ñ]", "", "".join(c for c in w if unicodedata.category(c) != "Mn"))


def _f(t):
    return ImageFont.truetype(FUENTE, t)


def crear_png(valor, etiqueta, ruta):
    m = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    fv, fe = _f(74), _f(26)
    while m.textlength(valor, font=fv) > 400 and fv.size > 44:
        fv = _f(fv.size - 4)
    et = etiqueta.upper()
    ancho = int(max(m.textlength(valor, font=fv), m.textlength(et, font=fe))) + 76
    alto = fv.size + 28 + 40 + 36
    sombra = Image.new("RGBA", (ancho + 40, alto + 40), (0, 0, 0, 0))
    ImageDraw.Draw(sombra).rounded_rectangle((20, 24, ancho + 20, alto + 24), 26, fill=(0, 0, 0, 120))
    im = sombra.filter(ImageFilter.GaussianBlur(10))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((20, 20, ancho + 20, alto + 20), 26, fill=(14, 14, 16, 228))
    d.rounded_rectangle((20, 20, 30, alto + 20), 5, fill=AMARILLO + (255,))
    d.text((52, 30), valor, font=fv, fill=AMARILLO + (255,))
    d.text((54, 30 + fv.size + 18), et, font=fe, fill=BLANCO + (235,))
    im.save(ruta)
    return ruta


def ubicar(palabras, dicho_como, texto_guion=""):
    """Inicio (seg) de la frase donde se dice la cifra, según los tiempos reales de la voz. None si no se encuentra."""
    objetivo = [_norm(w) for w in dicho_como.split() if _norm(w)]
    if not objetivo or not palabras:
        return None
    pal = [_norm(p[0]) for p in palabras]
    n = len(objetivo)
    mejor, idx = 0.0, None
    for i in range(0, max(1, len(pal) - n + 1)):
        r = difflib.SequenceMatcher(None, objetivo, pal[i:i + n], autojunk=False).ratio()
        if r > mejor:
            mejor, idx = r, i
    if idx is None or mejor < 0.6:
        return None
    return palabras[idx][1], palabras[min(len(palabras) - 1, idx + n - 1)][2]


def construir(g, palabras, carpeta, dur_total):
    """Devuelve [(png, t_inicio, t_fin)] con las tarjetas de dato ya ubicadas en el tiempo."""
    os.makedirs(carpeta, exist_ok=True)
    out = []
    for k, d in enumerate((g.get("datos") or [])[:2]):
        try:
            valor, et, como = str(d.get("valor", "")).strip(), str(d.get("etiqueta", "")).strip(), str(d.get("dicho_como", "")).strip()
            if not (valor and et and como) or len(valor) > 14:
                continue
            u = ubicar(palabras, como)
            if u is None:
                print(f"   (dato '{valor}': no encontré dónde se dice; no se muestra)")
                continue
            t0 = max(0.3, u[0] - 0.1)
            t1 = min(dur_total - 0.3, max(u[1] + 0.9, t0 + DURACION))
            if out and t0 < out[-1][2] + 0.4:
                continue
            out.append((crear_png(valor, et, os.path.join(carpeta, f"dato{k}.png")), t0, t1))
        except Exception as e:
            print("   ! tarjeta de dato:", type(e).__name__, e)
    return out


# ------------------------------------------------------------------ mapa sobrio de Paraguay
import json

CIUDADES = {  # nombre: (lat, lon)
    "asuncion": (-25.2637, -57.5759), "ciudad del este": (-25.5097, -54.6111), "encarnacion": (-27.3306, -55.8667),
    "luque": (-25.2667, -57.4872), "san lorenzo": (-25.34, -57.5081), "lambare": (-25.3469, -57.6064),
    "fernando de la mora": (-25.3167, -57.5667), "capiata": (-25.3556, -57.4472), "limpio": (-25.1667, -57.4833),
    "nemby": (-25.3906, -57.5358), "mariano roque alonso": (-25.2078, -57.5322), "pedro juan caballero": (-22.5469, -55.7333),
    "concepcion": (-23.4064, -57.4344), "villarrica": (-25.7500, -56.4333), "coronel oviedo": (-25.4500, -56.4400),
    "caaguazu": (-25.4667, -56.0167), "pilar": (-26.8667, -58.3000), "salto del guaira": (-24.0583, -54.3083),
    "filadelfia": (-22.3500, -60.0333), "san pedro": (-24.0000, -56.5000), "villa hayes": (-25.0900, -57.5200),
    "caacupe": (-25.3833, -57.1500), "aregua": (-25.3000, -57.3833), "itaugua": (-25.3833, -57.3500),
    "hernandarias": (-25.4000, -54.6333), "presidente franco": (-25.5333, -54.6167), "san antonio": (-25.4000, -57.5500),
}


def _contorno():
    f = json.load(open(os.path.join(RAIZ, "assets", "paraguay.geojson")))
    g = f["geometry"]
    anillos = g["coordinates"] if g["type"] == "Polygon" else [p[0] for p in g["coordinates"]]
    return anillos[0] if g["type"] == "Polygon" else anillos[0]


def crear_mapa(lugar, ruta):
    """Tarjeta con el contorno de Paraguay y un punto en la ciudad. Devuelve None si no tenemos esa ciudad."""
    clave = _norm(lugar).replace("ciudad", "ciudad")
    clave = next((k for k in CIUDADES if _norm(k) == clave), None)
    if clave is None:
        return None
    pts = _contorno()
    lons, lats = [p[0] for p in pts], [p[1] for p in pts]
    lo0, lo1, la0, la1 = min(lons), max(lons), min(lats), max(lats)
    import math
    k = math.cos(math.radians((la0 + la1) / 2))
    ancho_mapa = 200
    esc = ancho_mapa / ((lo1 - lo0) * k)
    alto_mapa = int((la1 - la0) * esc)

    def xy(lat, lon):
        return 20 + 22 + (lon - lo0) * k * esc, 20 + 22 + (la1 - lat) * esc
    W_, H_ = ancho_mapa + 44 + 40, alto_mapa + 44 + 40 + 56
    im = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    sombra = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    ImageDraw.Draw(sombra).rounded_rectangle((20, 24, W_ - 20, H_ - 16), 26, fill=(0, 0, 0, 120))
    im = sombra.filter(ImageFilter.GaussianBlur(10))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((20, 20, W_ - 20, H_ - 20), 26, fill=(14, 14, 16, 228))
    d.rounded_rectangle((20, 20, 30, H_ - 20), 5, fill=AMARILLO + (255,))
    poli = [xy(la, lo) for lo, la in pts]
    d.polygon(poli, fill=(58, 58, 64, 255), outline=(200, 200, 205, 255))
    d.line(poli + [poli[0]], fill=(210, 210, 215, 255), width=2)
    cx, cy = xy(*CIUDADES[clave])
    for r, a in ((22, 70), (14, 130)):
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=AMARILLO + (a,))
    d.ellipse((cx - 8, cy - 8, cx + 8, cy + 8), fill=AMARILLO + (255,), outline=(14, 14, 16, 255), width=3)
    d.text((46, H_ - 20 - 50), lugar.upper(), font=_f(28), fill=BLANCO + (240,))
    im.save(ruta)
    return ruta, H_


def construir_mapa(g, palabras, carpeta, dur_total, ocupadas):
    lugar = str(g.get("lugar") or "").strip()
    if not lugar:
        return None
    os.makedirs(carpeta, exist_ok=True)
    r = crear_mapa(lugar, os.path.join(carpeta, "mapa.png"))
    if r is None:
        return None
    u = ubicar(palabras, lugar.split()[0] if len(lugar.split()) == 1 else lugar)
    if u is None:
        return None
    t0 = max(0.3, u[0] - 0.1)
    t1 = min(dur_total - 0.3, t0 + DURACION)
    if any(not (t1 + 0.3 < a or t0 > b + 0.3) for _, a, b in ocupadas):
        return None
    return (r[0], t0, t1)
