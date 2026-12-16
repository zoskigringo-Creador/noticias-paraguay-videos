"""Fotos de la propia nota (prioridad) + stock (Pixabay) de relleno + tarjetas de respaldo."""
import hashlib
import io
import os
import random
import time

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageOps

import noticias
from config import PEXELS_URL

W, H = 1080, 1920
COLORES = [(20, 60, 130), (130, 30, 40), (25, 100, 70), (90, 50, 130), (150, 90, 20)]


def _tarjeta(ruta, i):
    c = COLORES[i % len(COLORES)]
    im = Image.new("RGB", (W, H), c)
    d = ImageDraw.Draw(im)
    for k in range(0, H, 8):
        f = k / H
        d.line([(0, k), (W, k)], fill=(int(c[0] * (1 - f * .6)), int(c[1] * (1 - f * .6)), int(c[2] * (1 - f * .6))))
    im.save(ruta, quality=90)
    return ruta


def componer_vertical(im):
    """Foto cualquiera -> lienzo 1080x1920. Horizontal: foto entera al centro sobre fondo desenfocado de sí misma."""
    im = ImageOps.exif_transpose(im).convert("RGB")
    w, h = im.size
    if h / w >= 1.45:                       # ya es vertical: recorte centrado
        return ImageOps.fit(im, (W, H), Image.LANCZOS, centering=(0.5, 0.4))
    fondo = ImageOps.fit(im, (W, H), Image.BILINEAR).filter(ImageFilter.GaussianBlur(28))
    fondo = Image.eval(fondo, lambda v: int(v * 0.55))
    esc = W / w
    nh = int(h * esc)
    if nh < H * 0.38:                       # muy panorámica: la agrandamos un poco
        esc = (H * 0.38) / h
        nh = int(H * 0.38)
    fg = im.resize((max(W, int(w * esc)), nh), Image.LANCZOS)
    if fg.width > W:
        x0 = (fg.width - W) // 2
        fg = fg.crop((x0, 0, x0 + W, nh))
    fondo.paste(fg, (0, (H - nh) // 2))
    return fondo


def _hash(im):
    p = im.convert("L").resize((8, 8))
    px = list(p.getdata()); m = sum(px) / 64
    return "".join("1" if v > m else "0" for v in px)


UA_BOT = {"User-Agent": "NoticiasParaguayBot/1.0 (https://github.com/zoskigringo-Creador/noticias-paraguay-videos; videos de noticias) python-requests",
          "Accept": "application/json"}


def _descargar_imagen(url, referer):
    cab = dict(UA_BOT) if "wikimedia.org" in url else dict(noticias.UA)
    r = requests.get(url, timeout=30, headers={**cab, "Referer": referer, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"})
    if r.status_code != 200 or len(r.content) < 15000:
        return None
    im = Image.open(io.BytesIO(r.content))
    im.load()
    if im.width < 480 or im.height < 300:
        return None
    return im


def de_la_nota(url_nota, carpeta, maximo=8, inicio=0):
    """Descarga las fotos de la nota y las deja listas en vertical. Devuelve lista de rutas."""
    os.makedirs(carpeta, exist_ok=True)
    rutas, vistos = [], set()
    try:
        urls = noticias.imagenes_articulo(url_nota, maximo + 4)
    except Exception as e:
        print("   ! no pude leer imágenes de la nota:", e)
        return []
    print(f"   {len(urls)} imágenes candidatas en la nota")
    for u in urls:
        if len(rutas) >= maximo:
            break
        try:
            im = None
            for v in dict.fromkeys([noticias._agrandar(u), u]):   # primero en grande; si el diario lo rechaza, la original
                try:
                    im = _descargar_imagen(v, url_nota)
                except Exception:
                    im = None
                if im is not None:
                    break
            if im is None:
                continue
            h = _hash(im)
            if h in vistos:
                continue
            vistos.add(h)
            p = os.path.join(carpeta, f"nota{inicio + len(rutas)}.jpg")
            componer_vertical(im).save(p, quality=90)
            rutas.append(p)
        except Exception as e:
            print("   ! imagen de la nota:", type(e).__name__, e)
    return rutas


def _pixabay(q, key):
    try:
        r = requests.get("https://pixabay.com/api/", params={
            "key": key, "q": q, "image_type": "photo", "orientation": "vertical",
            "per_page": 20, "safesearch": "true", "min_height": 1000}, timeout=25)
        if r.status_code != 200:
            print("   ! Pixabay", r.status_code, r.text[:150]); return []
        return [("px%s" % h["id"], h.get("largeImageURL") or h["webformatURL"]) for h in r.json().get("hits", [])]
    except Exception as e:
        print("   ! Pixabay:", e); return []


def _pexels(q, key):
    try:
        r = requests.get(PEXELS_URL, headers={"Authorization": key},
                         params={"query": q, "orientation": "portrait", "per_page": 8, "size": "medium"}, timeout=25)
        fotos = r.json().get("photos", []) if r.status_code == 200 else []
        return [("pe%s" % f["id"], f["src"].get("large2x") or f["src"]["large"]) for f in fotos]
    except Exception as e:
        print("   ! Pexels:", e); return []


def stock(consultas, carpeta, cantidad, inicio=0):
    os.makedirs(carpeta, exist_ok=True)
    kpix, kpex = os.getenv("PIXABAY_API_KEY"), os.getenv("PEXELS_API_KEY")
    rutas, usados = [], set()
    for q in consultas + ["city street", "news"]:
        if len(rutas) >= cantidad or not (kpix or kpex):
            break
        cand = (_pixabay(q, kpix) if kpix else []) + (_pexels(q, kpex) if kpex and not kpix else [])
        random.shuffle(cand)
        for idf, url in cand:
            if idf in usados:
                continue
            usados.add(idf)
            try:
                time.sleep(0.4)
                r = requests.get(url, timeout=40, headers=noticias.UA)
                if r.status_code != 200 or "image" not in r.headers.get("content-type", ""):
                    print(f"   ! stock HTTP {r.status_code} {r.headers.get('content-type', '')} {r.text[:80]!r}")
                    continue
                p = os.path.join(carpeta, f"stock{inicio + len(rutas)}.jpg")
                componer_vertical(Image.open(io.BytesIO(r.content))).save(p, quality=90)
                rutas.append(p)
                break
            except Exception as e:
                print("   ! descarga imagen:", type(e).__name__, e)
    return rutas


def _miniatura(ruta):
    im = Image.open(ruta).convert("RGB")
    im.thumbnail((360, 640))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=72)
    return b.getvalue()


def commons(consultas, carpeta, cantidad, inicio=0):
    """Fotos reales de Wikimedia Commons por nombre del club, lugar, institución o persona pública."""
    os.makedirs(carpeta, exist_ok=True)
    rutas, vistos = [], set()
    for q in consultas[:5]:
        if len(rutas) >= cantidad:
            break
        try:
            r = requests.get("https://commons.wikimedia.org/w/api.php", headers=UA_BOT, timeout=25, params={
                "action": "query", "format": "json", "generator": "search", "gsrsearch": q, "gsrnamespace": 6,
                "gsrlimit": 8, "prop": "imageinfo", "iiprop": "url|size|mime", "iiurlwidth": 1280})
            if r.status_code != 200:
                print("   ! Commons HTTP", r.status_code, r.text[:120])
                continue
            paginas = (r.json().get("query") or {}).get("pages", {}).values()
        except Exception as e:
            print("   ! Commons:", e)
            continue
        for pg in sorted(paginas, key=lambda x: x.get("index", 99)):
            info = (pg.get("imageinfo") or [{}])[0]
            url = info.get("thumburl") or info.get("url")
            if not url or info.get("mime") not in ("image/jpeg", "image/png") or info.get("width", 0) < 800:
                continue
            if url in vistos or any(x in pg.get("title", "").lower() for x in ("logo", "escudo", "map", "mapa", "flag", "bandera", "diagram")):
                continue
            vistos.add(url)
            try:
                im = _descargar_imagen(url, "https://commons.wikimedia.org/")
                if im is None:
                    continue
                p = os.path.join(carpeta, f"wiki{inicio + len(rutas)}.jpg")
                componer_vertical(im).save(p, quality=90)
                rutas.append(p)
                if len(rutas) >= cantidad:
                    break
            except Exception as e:
                print("   ! imagen Commons:", type(e).__name__, e)
    return rutas


def _curar(titulo, guion, rutas, ia):
    """Quita las fotos que no tienen que ver con la noticia. Si la visión no responde, deja todas."""
    if not rutas:
        return []
    ok = ia.curar_imagenes(titulo, guion, [(r, _miniatura(r)) for r in rutas])
    if ok is None:
        return rutas
    if len(ok) < len(rutas):
        print(f"   visión: {len(ok)} de {len(rutas)} fotos sirven")
    return [rutas[i] for i in ok]


def buscar(url_nota, g, carpeta, cantidad, ia, relacionadas=()):
    """Fotos que de verdad ilustran la noticia: 1) las de la nota, 2) las de otros diarios sobre el mismo hecho,
    3) Wikimedia por entidades, 4) stock específico. Cada tanda pasa por el revisor de visión.
    Devuelve (fotos válidas, resumen de dónde salieron)."""
    titulo, guion = g["titulo"], g["guion"]
    fuentes = {}
    validas = _curar(titulo, guion, de_la_nota(url_nota, carpeta, maximo=8), ia)
    fuentes["nota"] = len(validas)
    print(f"   fotos de la nota válidas: {len(validas)}")
    if len(validas) < 5:
        extra = []
        for k, u in enumerate(relacionadas):
            extra += de_la_nota(u, carpeta, maximo=3, inicio=100 + k * 10)
        extra = _curar(titulo, guion, extra, ia)
        fuentes["relacionadas"] = len(extra)
        print(f"   fotos de notas relacionadas válidas: {len(extra)}")
        validas += extra
    if len(validas) < 5 and g.get("entidades"):
        extra = _curar(titulo, guion, commons(g["entidades"], carpeta, 8, inicio=200), ia)
        fuentes["wikimedia"] = len(extra)
        print(f"   fotos de Wikimedia válidas: {len(extra)}")
        validas += extra
    if len(validas) < 4:
        extra = _curar_estricto(titulo, guion, stock(g.get("imagenes", []), carpeta, 8, inicio=300), ia)
        fuentes["stock"] = len(extra)
        print(f"   fotos de stock válidas: {len(extra)}")
        validas += extra
    if len(validas) < 2:
        print("   pocas fotos buenas, segundo intento con escenas del hecho")
        simples = [" ".join(e.split()[:2]) for e in (g.get("entidades") or [])]
        extra = _curar(titulo, guion, commons(simples, carpeta, 6, inicio=400), ia) if simples else []
        extra += _curar_estricto(titulo, guion, stock(ia.consultas_stock(titulo, guion), carpeta, 8, inicio=500), ia)
        fuentes["segundo intento"] = len(extra)
        print(f"   fotos del segundo intento válidas: {len(extra)}")
        validas += extra
    if not validas:
        validas = [_tarjeta(os.path.join(carpeta, f"tarjeta{i}.jpg"), i) for i in range(2)]
    resumen = ", ".join(f"{k} {v}" for k, v in fuentes.items() if v)
    return validas[:cantidad], resumen or "sin fotos (tarjetas de color)"


def _curar_estricto(titulo, guion, rutas, ia):
    """Para stock: si la visión no responde, NO se usa (mejor ninguna que una foto cualquiera)."""
    if not rutas:
        return []
    ok = ia.curar_imagenes(titulo, guion, [(r, _miniatura(r)) for r in rutas])
    return [rutas[i] for i in ok] if ok else []
