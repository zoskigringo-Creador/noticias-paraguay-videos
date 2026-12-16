"""Lee noticias de los diarios paraguayos (RSS y, si falla, la portada) + tendencias."""
import re
import time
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


def _desde_rss(fuente):
    out = []
    for u in fuente["rss"]:
        txt = _get(u)
        if not txt:
            continue
        feed = feedparser.parse(txt)
        for e in feed.entries[:40]:
            if e.get("title") and e.get("link"):
                out.append({"titulo": e.title.strip(), "url": e.link, "fuente": fuente["nombre"]})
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
        out.append({"titulo": texto, "url": href, "fuente": fuente["nombre"]})
    return out[:40]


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
    """Búsquedas en tendencia en Paraguay (Google Trends) como pista de lo que la gente consume."""
    txt = _get(TRENDS_RSS)
    if not txt:
        return []
    feed = feedparser.parse(txt)
    return [e.title for e in feed.entries[:25]]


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


_MAL = re.compile(r"logo|icon|favicon|avatar|sprite|placeholder|banner|publicidad|/ads?/|pixel|blank|default|1x1|facebook|twitter|whatsapp|share", re.I)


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
        if not u.startswith("http") or _MAL.search(urlparse(u).path):
            return
        clave = u.split("?")[0]
        if all(clave != x.split("?")[0] for x in out):
            out.append(u)

    for prop in ("og:image", "og:image:secure_url", "twitter:image"):
        for m in soup.find_all("meta", attrs={"property": prop}) + soup.find_all("meta", attrs={"name": prop}):
            agregar(m.get("content"))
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
