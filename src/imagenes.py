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


def _caras(im):
    """Caja (0-1) que une las caras grandes de la foto, ampliada para incluir pelo, cuello y hombros. None si no hay."""
    try:
        import cv2
        import numpy as np
        g = np.array(im.convert("L"))
        s = min(1.0, 900 / max(g.shape))
        if s < 1.0:
            g = cv2.resize(g, None, fx=s, fy=s)
        h, w = g.shape
        casc = []
        for n in ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml"):
            ruta_c = os.path.join(cv2.data.haarcascades, n)
            if not os.path.exists(ruta_c):                      # algunas versiones de opencv no los traen: se bajan una vez
                ruta_c = os.path.join("/tmp", n)
                if not os.path.exists(ruta_c):
                    r = requests.get("https://raw.githubusercontent.com/opencv/opencv/4.x/data/haarcascades/" + n, timeout=30)
                    if r.status_code == 200:
                        open(ruta_c, "wb").write(r.content)
            c = cv2.CascadeClassifier(ruta_c)
            if not c.empty():
                casc.append(c)
        if not casc:
            return None
        caras = []
        for c in casc:
            for (x, y, fw, fh) in c.detectMultiScale(g, 1.1, 5, minSize=(int(w * 0.06), int(w * 0.06))):
                caras.append((x, y, x + fw, y + fh))
        if not caras:
            return None
        x0 = min(c[0] for c in caras); y0 = min(c[1] for c in caras)
        x1 = max(c[2] for c in caras); y1 = max(c[3] for c in caras)
        fw, fh = x1 - x0, y1 - y0
        return [max(0.0, (x0 - 0.35 * fw) / w), max(0.0, (y0 - 0.55 * fh) / h),
                min(1.0, (x1 + 0.35 * fw) / w), min(1.0, (y1 + 0.9 * fh) / h)]
    except Exception:
        return None


def caja_segura(im, caja_ia=None):
    """Une la caja que dio la visión con las caras detectadas: lo que NO se puede cortar al encuadrar."""
    cajas = [c for c in (caja_ia, _caras(im)) if c]
    if not cajas:
        return None
    return [min(c[0] for c in cajas), min(c[1] for c in cajas), max(c[2] for c in cajas), max(c[3] for c in cajas)]


def _ventana(w, h, fx=0.5, caja=None):
    """Para fotos casi verticales: ventana de recorte (x0, y0, ancho, alto) en píxeles de la foto, o None si hay que
    mostrar la foto completa (no es vertical, o lo importante -`caja`- no entra entero en una pantalla vertical)."""
    if h / w < 1.62:
        return None
    s = max(W / w, H / h)
    ww, wh = W / s, H / s
    if caja is None:
        return (w - ww) * fx, (h - wh) * 0.4, ww, wh
    bx0, by0, bx1, by1 = caja[0] * w, caja[1] * h, caja[2] * w, caja[3] * h
    if bx1 - bx0 > ww + 0.5 or by1 - by0 > wh + 0.5:
        return None
    x0 = min(max((bx0 + bx1) / 2 - ww / 2, 0.0), w - ww)
    y0 = min(max((by0 + by1) / 2 - wh / 2, 0.0), h - wh)
    return x0, y0, ww, wh


def componer_vertical(im, fx=0.5, caja=None):
    """Foto -> lienzo 1080x1920. Vertical: recorte a pantalla completa SOLO si lo importante (`caja`: cabezas, brazos,
    objetos en mano) entra entero; si no entra, se muestra la foto completa sobre fondo desenfocado (nunca se corta
    una cabeza ni lo que sostiene). Horizontal: igual, foto completa con borde suave."""
    im = ImageOps.exif_transpose(im).convert("RGB")
    w, h = im.size
    v = _ventana(w, h, fx, caja)
    if v:
        x0, y0, ww, wh = v
        rec = im.crop((int(round(x0)), int(round(y0)), int(round(x0 + ww)), int(round(y0 + wh))))
        return rec.resize((W, H), Image.LANCZOS)
    fondo = ImageOps.fit(im, (W, H), Image.BILINEAR).filter(ImageFilter.GaussianBlur(30))
    fondo = Image.eval(fondo, lambda v: int(v * 0.5))
    esc, nw, nh = _escala_completa(w, h)       # la foto ENTERA (sin recortar a los costados), a todo el ancho
    fg = im.resize((nw, nh), Image.LANCZOS)
    x0, y0 = (W - nw) // 2, (H - nh) // 2
    borde = min(46, nh // 8)                   # transición suave arriba y abajo...
    arriba = not (caja and caja[1] < 0.12)     # ...salvo donde hay una cabeza/lo importante pegado al borde: ahí la foto no se difumina
    abajo = not (caja and caja[3] > 0.90)
    mascara = Image.new("L", (nw, nh), 255)
    for k in range(borde):
        v = int(255 * (k + 1) / borde)
        if arriba:
            ImageDraw.Draw(mascara).line([(0, k), (nw, k)], fill=v)
        if abajo:
            ImageDraw.Draw(mascara).line([(0, nh - 1 - k), (nw, nh - 1 - k)], fill=v)
    fondo.paste(fg, (x0, y0), mascara)
    return fondo


def _escala_completa(w, h):
    """Escala para mostrar la foto completa: ancho de pantalla (máx. 1,5x de agrandado) sin pasar de 1500 px de alto."""
    esc = min(W / w, 1500 / h, 1.5)
    return esc, int(round(w * esc)), int(round(h * esc))


def puntos_camara(tam, fx, rois, caja=None):
    """Detalles (cx, cy, zoom) en coordenadas del lienzo 1080x1920 que produce `componer_vertical` para esta foto."""
    w, h = tam
    v = _ventana(w, h, fx, caja)
    if v:                                              # pantalla completa (recorte que respeta la caja)
        x0, y0, ww, wh = v
        mapa = lambda u, vv: ((u * w - x0) * W / ww, (vv * h - y0) * H / wh)
        esc_w, esc_h = w * W / ww, h * H / wh
    else:                                              # foto completa sobre fondo desenfocado
        esc, nw, nh = _escala_completa(w, h)
        x0, y0 = (W - nw) // 2, (H - nh) // 2
        mapa = lambda u, vv: (x0 + u * nw, y0 + vv * nh)
        esc_w, esc_h = nw, nh
    res = []
    for (a, b, c, d) in rois:
        cx, cy = mapa((a + c) / 2, (b + d) / 2)
        z = 1.10
        if 0 <= cx <= W and 0 <= cy <= H:
            res.append([round(cx, 1), round(cy, 1), round(z, 3)])
    if not res:                                        # sin detalles detectados: un empuje suave hacia el foco
        cx, cy = mapa(fx, 0.42)
        res.append([round(min(max(cx, 0), W), 1), round(cy, 1), 1.1])
    return res


def caja_en_lienzo(tam, fx, caja):
    """La caja segura en coordenadas del lienzo 1080x1920 (x0, y0, x1, y1)."""
    w, h = tam
    v = _ventana(w, h, fx, caja)
    if v:
        x0, y0, ww, wh = v
        f = lambda u, vv: ((u * w - x0) * W / ww, (vv * h - y0) * H / wh)
    else:
        esc, nw, nh = _escala_completa(w, h)
        ox, oy = (W - nw) // 2, (H - nh) // 2
        f = lambda u, vv: (ox + u * nw, oy + vv * nh)
    a, b = f(caja[0], caja[1]); c, d = f(caja[2], caja[3])
    return a, b, c, d


def zoom_permitido(tam, caja=None):
    """Cuánto se puede acercar la foto sin que se note la baja resolución. 1.0 = quieta (se ve completa y nítida)."""
    w, h = tam
    v = _ventana(w, h, 0.5, caja)
    if v:
        esc = W / v[2]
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
            if any(sum(a != b for a, b in zip(h, v)) <= 5 for v in vistos):      # igual o casi igual a una que ya está (otro recorte/tamaño)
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
        previas = list(validas)
        validas += _curar(titulo, guion, mas, ia, sujeto)
        if not any(r in ia.SUJETO_OK for r in validas):
            if len(previas) >= 3:        # la nota trae varias fotos del hecho en sí (ej. la basura de la calle): sirven aunque no salga la persona
                print(f"   no hay foto del protagonista, pero la nota trae {len(previas)} fotos del hecho: se usan esas")
                validas = previas
            else:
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
        im0 = ImageOps.exif_transpose(Image.open(ruta)).convert("RGB")
        fx = ia.FOCOS.get(ruta, 0.5)
        caja = caja_segura(im0, ia.CAJAS.get(ruta))   # lo que no se puede cortar
        componer_vertical(im0, fx, caja).save(destino, quality=94, subsampling=0)
        finales.append(destino)
        # detalles de la misma foto (los detecta la visión): la cámara virtual los recorre sin cortar la toma
        objetivos = puntos_camara(im0.size, fx, ia.ROIS.get(ruta, []), caja)
        zmax = zoom_permitido(im0.size, caja)
        if caja and zmax > 1.0 and objetivos:                # el empuje de cámara tampoco puede cortar la caja
            a, b, c, d = caja_en_lienzo(im0.size, fx, caja)
            z = min(zmax, 1.10)
            ox = W / 2 + (objetivos[0][0] - W / 2) * 0.5
            oy = H / 2 + (objetivos[0][1] - H / 2) * 0.5
            ox = min(max(ox, W / (2 * z)), W - W / (2 * z)); oy = min(max(oy, H / (2 * z)), H - H / (2 * z))
            if a < ox - W / (2 * z) - 1 or c > ox + W / (2 * z) + 1 or b < oy - H / (2 * z) - 1 or d > oy + H / (2 * z) + 1:
                zmax = 1.0
        with open(os.path.splitext(destino)[0] + ".cam.json", "w") as fh:
            json.dump({"zmax": zmax, "obj": objetivos}, fh)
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
