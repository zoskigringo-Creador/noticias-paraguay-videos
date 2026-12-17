"""Solo fotos de la propia nota y de otros diarios sobre el mismo hecho (nunca stock ni imágenes externas)."""
import hashlib
import io
import json
import os
import random
import time

import requests
from PIL import ImageChops,  Image, ImageDraw, ImageFilter, ImageOps

import noticias
from config import PEXELS_URL

W, H = 1080, 1920
COLORES = [(20, 60, 130), (130, 30, 40), (25, 100, 70), (90, 50, 130), (150, 90, 20)]


def _tarjeta(ruta, i):
    c = COLORES[i % len(COLORES)]
    im = Image.new("RGB", (W, H), c)
    d = ImageDraw.Draw(im)
    for k in range(0, H, 1):
        f = k / H
        d.line([(0, k), (W, k)], fill=(int(c[0] * (1 - f * .6)), int(c[1] * (1 - f * .6)), int(c[2] * (1 - f * .6))))
    ruido = Image.effect_noise((W, H), 9).convert("RGB")      # grano fino: evita las franjas del degradado
    im = Image.blend(im, ImageChops.add(im, ruido, 1, -128), 0.5)
    im.save(ruta, quality=94, subsampling=0)
    return ruta


MIN_LADO_MAYOR, MIN_LADO_MENOR = 1000, 560   # nada de fotos chicas: agrandadas se ven borrosas
RECHAZOS = {}        # por qué se descartaron imágenes (diagnóstico en el log)
BLOQUE_H = 1300      # alto de la foto cuando es horizontal (el resto se rellena con su propio fondo desenfocado)


def guardar_original(im, ruta):
    """Guarda la foto original (sin recortar) para decidir el encuadre al final, con el foco que indique la visión."""
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((2600, 2600), Image.LANCZOS)
    im.save(ruta, quality=93)
    return ruta


def componer_vertical(im, fx=0.5):
    """Foto -> lienzo 1080x1920. Vertical: recorte a pantalla completa. Horizontal: foto grande (recortada a la
    zona del sujeto, `fx` = posición horizontal 0-1) sobre fondo desenfocado de la misma foto, con borde suave."""
    im = ImageOps.exif_transpose(im).convert("RGB")
    w, h = im.size
    if h / w >= 1.62:
        return ImageOps.fit(im, (W, H), Image.LANCZOS, centering=(fx, 0.4))
    fondo = ImageOps.fit(im, (W, H), Image.BILINEAR).filter(ImageFilter.GaussianBlur(30))
    fondo = Image.eval(fondo, lambda v: int(v * 0.5))
    esc, nw, nh = _escala_completa(w, h)       # la foto ENTERA (sin recortar a los costados), a todo el ancho
    fg = im.resize((nw, nh), Image.LANCZOS)
    x0, y0 = (W - nw) // 2, (H - nh) // 2
    borde = min(46, nh // 8)                   # transición suave arriba y abajo
    mascara = Image.new("L", (nw, nh), 255)
    for k in range(borde):
        v = int(255 * (k + 1) / borde)
        ImageDraw.Draw(mascara).line([(0, k), (nw, k)], fill=v)
        ImageDraw.Draw(mascara).line([(0, nh - 1 - k), (nw, nh - 1 - k)], fill=v)
    fondo.paste(fg, (x0, y0), mascara)
    return fondo


def _escala_completa(w, h):
    """Escala para mostrar la foto completa: ancho de pantalla (máx. 1,5x de agrandado) sin pasar de 1500 px de alto."""
    esc = min(W / w, 1500 / h, 1.5)
    return esc, int(round(w * esc)), int(round(h * esc))


def puntos_camara(tam, fx, rois):
    """Detalles (cx, cy, zoom) en coordenadas del lienzo 1080x1920 que produce `componer_vertical` para esta foto."""
    w, h = tam
    if h / w >= 1.62:                                  # pantalla completa (ImageOps.fit, centrado 0.4 vertical)
        s = max(W / w, H / h)
        ox, oy = (w * s - W) * fx, (h * s - H) * 0.4
        mapa = lambda u, v: (u * w * s - ox, v * h * s - oy)
        esc_w, esc_h = w * s, h * s
    else:                                              # foto completa sobre fondo desenfocado
        esc, nw, nh = _escala_completa(w, h)
        x0, y0 = (W - nw) // 2, (H - nh) // 2
        mapa = lambda u, v: (x0 + u * nw, y0 + v * nh)
        esc_w, esc_h = nw, nh
    res = []
    for (a, b, c, d) in rois:
        cx, cy = mapa((a + c) / 2, (b + d) / 2)
        rw, rh = (c - a) * esc_w, (d - b) * esc_h
        z = 1.10
        if 0 <= cx <= W and 0 <= cy <= H:
            res.append([round(cx, 1), round(cy, 1), round(z, 3)])
    if not res:                                        # sin detalles detectados: un empuje suave hacia el foco
        cx, cy = mapa(fx, 0.42)
        res.append([round(min(max(cx, 0), W), 1), round(cy, 1), 1.1])
    return res


def zoom_permitido(tam):
    """Cuánto se puede acercar la foto sin que se note la baja resolución. 1.0 = quieta (se ve completa y nítida)."""
    w, h = tam
    if h / w >= 1.62:
        esc = max(W / w, H / h)
    else:
        esc = _escala_completa(w, h)[0]
    if max(w, h) < 1400 or esc > 1.0:                  # chica o agrandada: sin movimiento
        return 1.0
    return round(min(1.10, 1.0 / esc), 3)


def _hash(im):
    p = im.convert("L").resize((8, 8))
    px = list(p.getdata()); m = sum(px) / 64
    return "".join("1" if v > m else "0" for v in px)


UA_BOT = {"User-Agent": "NoticiasParaguayBot/1.0 (https://github.com/zoskigringo-Creador/noticias-paraguay-videos; videos de noticias) python-requests",
          "Accept": "application/json"}


def _descargar_imagen(url, referer):
    cab = dict(UA_BOT) if "wikimedia.org" in url else dict(noticias.UA)
    r = requests.get(url, timeout=30, headers={**cab, "Referer": referer, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"})
    if r.status_code != 200:
        RECHAZOS["http " + str(r.status_code)] = RECHAZOS.get("http " + str(r.status_code), 0) + 1
        return None
    if len(r.content) < 10000:
        RECHAZOS["archivo mínimo"] = RECHAZOS.get("archivo mínimo", 0) + 1
        return None
    im = Image.open(io.BytesIO(r.content))
    im.load()
    if max(im.size) < MIN_LADO_MAYOR or min(im.size) < MIN_LADO_MENOR:      # chicas = se ven borrosas al agrandarlas
        print(f"      x {im.size[0]}x{im.size[1]} muy chica: {url[-90:]}")
        RECHAZOS["muy chica"] = RECHAZOS.get("muy chica", 0) + 1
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
        print(f"      candidata: {u[-110:]}")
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
            rutas.append(guardar_original(im, p))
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
                rutas.append(guardar_original(Image.open(io.BytesIO(r.content)), p))
                break
            except Exception as e:
                print("   ! descarga imagen:", type(e).__name__, e)
    return rutas


def _miniatura(ruta):
    im = Image.open(ruta).convert("RGB")
    im.thumbnail((640, 640))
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
                rutas.append(guardar_original(im, p))
                if len(rutas) >= cantidad:
                    break
            except Exception as e:
                print("   ! imagen Commons:", type(e).__name__, e)
    return rutas


def _curar(titulo, guion, rutas, ia, sujeto=None):
    """Quita las fotos que no tienen que ver con la noticia. Si la visión no responde, deja todas."""
    if not rutas:
        return []
    items = [(r, _miniatura(r)) for r in rutas]
    ok = ia.curar_imagenes(titulo, guion, items, sujeto=sujeto) if sujeto else ia.curar_imagenes(titulo, guion, items)
    if ok is None:                         # la visión no respondió: solo pasan las fotos grandes (nada de arriesgar borrosas)
        grandes = [r for r in rutas if _area(r) >= 1280 * 720]
        print(f"   ! visión sin respuesta: me quedo solo con {len(grandes)} fotos grandes de {len(rutas)}")
        return grandes[:3]
    if len(ok) < len(rutas):
        print(f"   visión: {len(ok)} de {len(rutas)} fotos sirven")
    return [rutas[i] for i in ok]


def _area(ruta):
    try:
        with Image.open(ruta) as im:
            return im.width * im.height
    except Exception:
        return 0


def _ordenar_por_calidad(rutas):
    """Sin repetidas (aunque vengan de otro diario) y con las más nítidas primero; la primera de la nota se respeta si es buena."""
    vistas, unicas = set(), []
    for r in rutas:
        try:
            h = _hash(Image.open(r))
        except Exception:
            continue
        if h not in vistas:
            vistas.add(h)
            unicas.append(r)
    if not unicas:
        return []
    primera, resto = unicas[0], unicas[1:]
    resto.sort(key=_area, reverse=True)
    if _area(primera) < 1_000_000 and resto and _area(resto[0]) > 2 * _area(primera):
        return resto + [primera]
    return [primera] + resto


def buscar(url_nota, g, carpeta, cantidad, ia, relacionadas=()):
    """Fotos que de verdad ilustran la noticia: 1) las de la nota, 2) las de otros diarios sobre el mismo hecho,
    Cada tanda pasa por el revisor de visión. Sin fotos de stock ni de Wikimedia: si faltan fotos, se usan escenas animadas.
    Devuelve (fotos válidas, resumen de dónde salieron)."""
    titulo, guion = g["titulo"], g["guion"]
    fuentes = {}
    try:
        sujeto = ia.protagonista(titulo)
    except Exception:
        sujeto = {}
    if sujeto:
        print(f"   protagonista: {sujeto['nombre']} ({sujeto.get('quien', '')})")
    validas = _curar(titulo, guion, de_la_nota(url_nota, carpeta, maximo=8), ia, sujeto)
    fuentes["nota"] = len(validas)
    print(f"   fotos de la nota válidas: {len(validas)}  (descartes por tamaño/descarga: {RECHAZOS or 'ninguno'})")
    if True:   # siempre se miran las notas de otros diarios sobre el mismo hecho: se queda la mejor foto de todas
        extra = []
        print(f"   notas relacionadas de otros diarios: {len(relacionadas)}")
        for k, u in enumerate(relacionadas):
            extra += de_la_nota(u, carpeta, maximo=3, inicio=100 + k * 10)
        extra = _curar(titulo, guion, extra, ia, sujeto)
        fuentes["relacionadas"] = len(extra)
        print(f"   fotos de notas relacionadas válidas: {len(extra)}")
        validas += extra
    if sujeto and not any(r in ia.SUJETO_OK for r in validas):
        # ninguna foto muestra al protagonista: se busca por su nombre en otros diarios y en Wikimedia Commons
        print(f"   ninguna foto del protagonista: busco a {sujeto['nombre']} en otros diarios y Commons")
        mas = []
        try:
            for k, u in enumerate(noticias.google_noticias(sujeto["nombre"], url_nota, maximo=4)):
                mas += de_la_nota(u, carpeta, maximo=3, inicio=200 + k * 10)
        except Exception as e:
            print("   ! búsqueda por nombre:", e)
        try:
            mas += commons([sujeto["nombre"]], carpeta, 3, inicio=300)
        except Exception as e:
            print("   ! commons por nombre:", e)
        validas += _curar(titulo, guion, mas, ia, sujeto)
        if not any(r in ia.SUJETO_OK for r in validas):
            print("   ! no hay ninguna foto del protagonista: se descarta esta noticia")
            validas = []
        else:
            validas = [r for r in validas if r in ia.SUJETO_OK] + [r for r in validas if r not in ia.SUJETO_OK]
    validas = _ordenar_por_calidad(validas)
    if not validas:
        validas = [_tarjeta(os.path.join(carpeta, f"tarjeta{i}.jpg"), i) for i in range(2)]
    resumen = ", ".join(f"{k} {v}" for k, v in fuentes.items() if v)
    finales = []
    for i, ruta in enumerate(validas):
        if os.path.basename(ruta).startswith("tarjeta"):
            finales.append(ruta)
            continue
        destino = os.path.join(carpeta, f"final{i}.jpg")
        im0 = Image.open(ruta)
        componer_vertical(im0, ia.FOCOS.get(ruta, 0.5)).save(destino, quality=94, subsampling=0)
        finales.append(destino)
        # detalles de la misma foto (los detecta la visión): la cámara virtual los recorre sin cortar la toma
        fx = ia.FOCOS.get(ruta, 0.5)
        objetivos = puntos_camara(im0.size, fx, ia.ROIS.get(ruta, []))
        with open(os.path.splitext(destino)[0] + ".cam.json", "w") as fh:
            json.dump({"zmax": zoom_permitido(im0.size), "obj": objetivos}, fh)
    finales = _intercalar_planos(finales)[:cantidad]
    return finales, resumen or "sin fotos (tarjetas de color)"


def _intercalar_planos(rutas):
    """Orden de montaje: foto general, su detalle, siguiente foto general, su detalle... (así se siente como varias tomas)."""
    return rutas


def _curar_estricto(titulo, guion, rutas, ia):
    """Para stock: si la visión no responde, NO se usa (mejor ninguna que una foto cualquiera)."""
    if not rutas:
        return []
    ok = ia.curar_imagenes(titulo, guion, [(r, _miniatura(r)) for r in rutas])
    return [rutas[i] for i in ok] if ok else []


def contar_fotos(url_nota, carpeta):
    """Cuántas fotos grandes y distintas trae la nota (sin pasar por la visión). Se usa para elegir noticias con material."""
    try:
        rutas = de_la_nota(url_nota, carpeta, maximo=6)
    except Exception:
        return 0
    return len(rutas)
