"""Lee noticias de los diarios paraguayos (RSS y, si falla, la portada) + tendencias."""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup

from config import FUENTES, PALABRAS_FUTBOL, TRENDS_RSS

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept-Language": "es-PY,es;q=0.9"}


def es_futbol(titulo, url=""):
    t = (titulo + " " + url).lower()
    if any(x in url.lower() for x in ["/deportes/futbol", "d10.ultimahora", "/futbol"]):
        return True
    return any(re.search(r"\b" + re.escape(p) + r"\b", t) for p in PALABRAS_FUTBOL)


_CACHE = {}


def _get(url, timeout=20):
    if url in _CACHE:
        return _CACHE[url]
    html = _get_directo(url, timeout)
    if html and len(_CACHE) < 40:
        _CACHE[url] = html
    return html


def _get_directo(url, timeout=20):
    try:
        r = requests.get(url, headers=UA, timeout=timeout)
        if r.status_code == 200:
            return r.text
        print(f"   ! {url} -> HTTP {r.status_code}")
    except Exception as e:
        print(f"   ! {url} -> {type(e).__name__}: {e}")
    return None


def _descubrir_rss(home):
    """Busca el RSS declarado en la portada (<link rel="alternate" type="application/rss+xml">) y rutas típicas."""
    urls = []
    html = _get(home)
    if html:
        soup = BeautifulSoup(html, "html.parser")
        for l in soup.find_all("link", rel=lambda r: r and "alternate" in r):
            if "rss" in (l.get("type") or "") or "atom" in (l.get("type") or ""):
                urls.append(urljoin(home, l.get("href", "")))
    urls += [urljoin(home, x) for x in ("feed/", "rss", "rss.xml", "feed")]
    return list(dict.fromkeys(u for u in urls if u.startswith("http")))[:5]


def _desde_rss(fuente):
    out = []
    for u in (fuente["rss"] or _descubrir_rss(fuente["home"])):
        txt = _get(u)
        if not txt:
            continue
        feed = feedparser.parse(txt)
        for e in feed.entries[:40]:
            if e.get("title") and e.get("link"):
                fecha = None
                for k in ("published_parsed", "updated_parsed"):
                    if e.get(k):
                        fecha = datetime(*e[k][:6], tzinfo=timezone.utc)
                        break
                out.append({"titulo": e.title.strip(), "url": e.link, "fuente": fuente["nombre"], "fecha": fecha})
        if out:
            break
    return out


def _desde_portada(fuente, url):
    html = _get(url)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    dom = urlparse(fuente["home"]).netloc.replace("www.", "")
    vistos, out = set(), []
    for a in soup.find_all("a", href=True):
        texto = " ".join(a.get_text(" ", strip=True).split())
        href = urljoin(url, a["href"]).split("#")[0].split("?")[0]
        p = urlparse(href)
        if dom.split(".")[0] not in p.netloc:
            continue
        ultimo = p.path.rstrip("/").split("/")[-1]
        if len(texto) < 35 or ultimo.count("-") < 3 or href in vistos:
            continue
        vistos.add(href)
        out.append({"titulo": texto, "url": href, "fuente": fuente["nombre"], "fecha": _fecha_de_url(href)})
    return out[:40]


VENTANA_HORAS = 26      # "noticia del día": publicada en las últimas ~26 h (alcanza para la tanda de la mañana)
PY = timezone(timedelta(hours=-3))


def _fecha_de_url(url):
    m = re.search(r"/(20\d\d)[/-](\d\d)[/-](\d\d)(?:/|-|$)", url)
    if m:
        try:
            return datetime(int(m[1]), int(m[2]), int(m[3]), 12, tzinfo=PY)
        except ValueError:
            return None
    return None


def fecha_publicada(url):
    """Fecha de publicación leída de la propia nota (meta article:published_time, JSON-LD, <time>)."""
    html = _get(url)
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    cand = []
    for attr in ({"property": "article:published_time"}, {"property": "og:article:published_time"},
                 {"name": "pubdate"}, {"itemprop": "datePublished"}, {"name": "date"}):
        m = soup.find("meta", attrs=attr)
        if m and m.get("content"):
            cand.append(m["content"])
    for sc in soup.find_all("script", type="application/ld+json"):
        cand += re.findall(r'"datePublished"\s*:\s*"([^"]+)"', sc.string or sc.get_text() or "")
    t = soup.find("time", attrs={"datetime": True})
    if t:
        cand.append(t["datetime"])
    for c in cand:
        try:
            d = datetime.fromisoformat(c.strip().replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=PY)
        except ValueError:
            continue
    return _fecha_de_url(url)


def es_reciente(fecha, ahora=None):
    ahora = ahora or datetime.now(timezone.utc)
    return fecha is not None and timedelta(hours=-2) <= (ahora - fecha) <= timedelta(hours=VENTANA_HORAS)


def solo_del_dia(items, maximo_consultas=160):
    """Descarta lo viejo. Las notas sin fecha en el RSS se consultan en paralelo leyendo la propia nota."""
    ahora = datetime.now(timezone.utc)
    ok, dudosas, viejas = [], [], 0
    for n in items:
        f = n.get("fecha")
        if f is None:
            dudosas.append(n)
        elif es_reciente(f, ahora):
            ok.append(n)
        else:
            viejas += 1
    # alcanza con las primeras de cada diario (están ordenadas por fecha en portada/RSS)
    por, consulta = {}, []
    for n in dudosas:
        por.setdefault(n["fuente"], []).append(n)
    while len(consulta) < maximo_consultas and any(por.values()):
        for k in por:
            if por[k] and len(consulta) < maximo_consultas:
                consulta.append(por[k].pop(0))
    with ThreadPoolExecutor(8) as ex:
        fechas = list(ex.map(lambda n: _seguro(fecha_publicada, n["url"]), consulta))
    sin_fecha = 0
    for n, f in zip(consulta, fechas):
        n["fecha"] = f
        if f is None:
            sin_fecha += 1
        elif es_reciente(f, ahora):
            ok.append(n)
        else:
            viejas += 1
    print(f"Frescas: {len(ok)} | descartadas por viejas: {viejas} | sin fecha legible: {sin_fecha}")
    return ok


def _seguro(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


def recolectar():
    todas = []
    for f in FUENTES:
        print(f"-> {f['nombre']}")
        items = _desde_rss(f)
        origen = "rss"
        if len(items) < 5:
            items = _desde_portada(f, f["home"])
            origen = "portada"
        dep = _desde_portada(f, f["deportes"]) if f.get("deportes") else []
        for d in dep:
            d["deporte_seccion"] = True
        print(f"   {len(items)} noticias ({origen}) + {len(dep)} de deportes")
        todas += items + dep

    # deduplicar por URL y por título parecido
    unicas, claves = [], set()
    for n in todas:
        k = re.sub(r"\W+", " ", n["titulo"].lower()).strip()[:60]
        if n["url"] in claves or k in claves:
            continue
        claves.add(n["url"]); claves.add(k)
        n["futbol"] = bool(n.pop("deporte_seccion", False) and es_futbol(n["titulo"], n["url"])) or es_futbol(n["titulo"], n["url"])
        unicas.append(n)
    print(f"Total únicas: {len(unicas)} (fútbol: {sum(n['futbol'] for n in unicas)})")
    return unicas


def tendencias():
    """Búsquedas en tendencia en Paraguay (Google Trends) con su volumen aproximado."""
    txt = _get(TRENDS_RSS)
    if not txt:
        return []
    feed = feedparser.parse(txt)
    out = []
    for e in feed.entries[:25]:
        trafico = e.get("ht_approx_traffic") or ""
        out.append(f"{e.title} ({trafico})" if trafico else e.title)
    return out


def mas_leidas(fuentes=None):
    """Mejor esfuerzo: títulos de los bloques 'lo más leído / más visto' de las portadas."""
    out = []
    for f in (fuentes or FUENTES):
        html = _get(f["home"])
        if not html:
            continue
        soup = BeautifulSoup(html, "html.parser")
        for h in soup.find_all(string=re.compile(r"m[aá]s\s+(le[ií]d|visto|popular)", re.I)):
            cont = h.find_parent(["section", "div", "aside"])
            for _ in range(3):
                if cont and len(cont.find_all("a", href=True)) >= 3:
                    break
                cont = cont.find_parent(["section", "div", "aside"]) if cont else None
            if not cont:
                continue
            for a in cont.find_all("a", href=True)[:8]:
                t = " ".join(a.get_text(" ", strip=True).split())
                if len(t) > 30:
                    out.append(urljoin(f["home"], a["href"]).split("?")[0])
            break
    return out


def leer_articulo(url):
    """Devuelve texto base del artículo (descripción + primeros párrafos)."""
    html = _get(url)
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    partes = []
    og = soup.find("meta", property="og:description")
    if og and og.get("content"):
        partes.append(og["content"].strip())
    for p in soup.find_all("p"):
        t = " ".join(p.get_text(" ", strip=True).split())
        if len(t) > 60:
            partes.append(t)
        if sum(len(x) for x in partes) > 2200:
            break
    return "\n".join(partes)[:2500]


_MAL = re.compile(r"logo|icon|favicon|avatar|sprite|placeholder|publicidad|(^|/)ads?[-_/]|pixel|blank|1x1|facebook|twitter|whatsapp|share", re.I)


def _mejor_srcset(srcset, base):
    mejor, ancho = None, -1
    for parte in srcset.split(","):
        trozos = parte.strip().split()
        if not trozos:
            continue
        w = 0
        if len(trozos) > 1 and trozos[1].endswith("w") and trozos[1][:-1].isdigit():
            w = int(trozos[1][:-1])
        if w >= ancho:
            mejor, ancho = urljoin(base, trozos[0]), w
    return mejor


def _nombre_archivo(u):
    """Nombre del archivo real (en CDN tipo Brightspot el original va dentro del parámetro url=)."""
    from urllib.parse import parse_qs, unquote
    p = urlparse(u)
    q = parse_qs(p.query).get("url")
    return unquote(urlparse(q[0]).path if q else p.path).split("/")[-1]


def imagenes_articulo(url, maximo=8):
    """URLs de las fotos de la propia nota (portada og:image primero, luego las del cuerpo)."""
    html = _get(url)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    out = []

    def agregar(u):
        if not u or u.startswith("data:"):
            return
        u = urljoin(url, u.strip())
        if not u.startswith("http") or _MAL.search(_nombre_archivo(u)):
            return
        if re.search(r"banner|\.gif(\?|$)|\.svg(\?|$)|/themes/|/assets/", u, re.I):   # publicidades y adornos del sitio: no ocupan lugar
            return
        clave = u.split("?")[0]
        if all(clave != x.split("?")[0] for x in out):
            out.append(u)

    for prop in ("og:image", "og:image:secure_url", "twitter:image"):
        for m in soup.find_all("meta", attrs={"property": prop}) + soup.find_all("meta", attrs={"name": prop}):
            agregar(m.get("content"))
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            datos = json.loads(sc.string or "")
        except Exception:
            continue
        for d in (datos if isinstance(datos, list) else [datos]):
            if not isinstance(d, dict):
                continue
            im = d.get("image")
            for x in (im if isinstance(im, list) else [im]):
                agregar(x.get("url") if isinstance(x, dict) else x)
    cuerpo = soup.find("article") or soup.find("main") or soup
    for im in cuerpo.find_all("img"):
        u = None
        if im.get("srcset"):
            u = _mejor_srcset(im["srcset"], url)
        u = u or im.get("data-src") or im.get("data-lazy-src") or im.get("src")
        w = str(im.get("width", "")).replace("px", "")
        if w.isdigit() and int(w) < 300:
            continue
        agregar(u)
    for src in cuerpo.find_all("source"):
        if src.get("srcset"):
            agregar(_mejor_srcset(src["srcset"], url))
    return out[:maximo]


def _agrandar(u):
    """Los diarios con Arc Resizer sirven miniaturas por defecto: pedimos más ancho si el enlace lo permite."""
    u = re.sub(r"-\d{2,4}x\d{2,4}(\.(?:jpe?g|png|webp))(\?|$)", r"\1\2", u)       # WordPress: la miniatura -300x169 -> la original
    if "/resizer/" in u and "width=" in u:
        try:
            w = int(re.search(r"width=(\d+)", u).group(1))
            h = re.search(r"height=(\d+)", u)
            if w < 1000:
                k = 1280 / w
                u = re.sub(r"width=\d+", "width=1280", u)
                if h:
                    u = re.sub(r"height=\d+", f"height={int(int(h.group(1)) * k)}", u)
        except Exception:
            pass
    return u


_STOP = set("para como pero sobre entre desde hasta tras ante este esta estos estas esto mas muy sus los las del con una uno por que fue son han hay sin ser tiene tienen".split())


def _tokens(t):
    import unicodedata
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return {w for w in re.findall(r"[a-z0-9]{4,}", t) if w not in _STOP}


def relacionadas(noticia, todas, minimo=0.3, maximo=4):
    """Notas de otros diarios que hablan de lo mismo (para tomar más fotos del mismo hecho)."""
    a = _tokens(noticia["titulo"])
    out = []
    for n in todas:
        if n["url"] == noticia["url"]:
            continue
        b = _tokens(n["titulo"])
        if not a or not b:
            continue
        comun = len(a & b)
        if comun >= 3 or comun / len(a | b) >= minimo or (comun >= 2 and comun / min(len(a), len(b)) >= 0.5):
            out.append((comun / len(a | b), n["url"]))
    return [u for _, u in sorted(out, reverse=True)[:maximo]]


def google_noticias(titulo, excluir_url="", maximo=4):
    """Notas de CUALQUIER diario sobre el mismo hecho, vía Google Noticias (RSS). Devuelve URLs reales de los diarios.
    Si no se puede resolver el enlace, se descarta: mejor menos notas que una equivocada."""
    import urllib.parse
    try:
        from googlenewsdecoder import gnewsdecoder
    except Exception as e:
        print("   ! googlenewsdecoder no disponible:", e)
        return []
    palabras = [w for w in re.findall(r"\w+", titulo) if len(w) > 2][:12]
    q = urllib.parse.quote(" ".join(palabras) + " when:2d")
    url = f"https://news.google.com/rss/search?q={q}&hl=es-419&gl=PY&ceid=PY:es-419"
    try:
        feed = feedparser.parse(requests.get(url, headers=UA, timeout=25).content)
    except Exception as e:
        print("   ! Google Noticias:", e)
        return []
    salida, vistos = [], set()
    for e in feed.entries[:10]:
        try:
            r = gnewsdecoder(e.link, interval=1)
            u = r.get("decoded_url") if r.get("status") else None
        except Exception:
            u = None
        if not u or u in vistos or u.split("?")[0] == excluir_url.split("?")[0]:
            continue
        vistos.add(u)
        salida.append(u)
        if len(salida) >= maximo:
            break
    return salida


def diagnostico_nota(url):
    """Muestra (en el log) qué material trae una nota: fotos, enlaces a fotos grandes, iframes y videos. Solo para revisar."""
    html = _get(url)
    if not html:
        print("   [diag] no pude leer la nota")
        return
    soup = BeautifulSoup(html, "html.parser")
    print(f"   [diag] {url}  ({len(html)} caracteres)")
    for im in soup.find_all("img")[:60]:
        a = {k: str(im.get(k))[-95:] for k in ("src", "data-src", "data-lazy-src", "srcset", "width", "height", "class") if im.get(k)}
        print("   [diag] img", a)
    for a in soup.find_all("a", href=True):
        if re.search(r"\.(jpe?g|png|webp)(\?|$)", a["href"], re.I):
            print("   [diag] enlace a foto:", a["href"][-110:])
    for t in soup.find_all(["iframe", "video", "source", "blockquote"]):
        print("   [diag]", t.name, {k: str(v)[:110] for k, v in t.attrs.items() if k in ("src", "data-src", "cite", "class", "type", "data-instgrm-permalink")})
    crudas = []
    for m in re.finditer(r"https?:\\?/\\?/[^\"'\s<>\\]+?\.(?:jpe?g|png|webp|mp4|m3u8)", html):
        u = m.group(0).replace("\\/", "/")
        if u not in crudas:
            crudas.append(u)
    print(f"   [diag] {len(crudas)} enlaces de foto/video en el HTML crudo:")
    for u in crudas[:40]:
        print("   [diag]  ", u[-120:])
    for pal in ("instagram", "gallery", "galeria", "swiper", "slick", "lightbox", "collage"):
        print(f"   [diag] '{pal}' aparece {html.lower().count(pal)} veces")
