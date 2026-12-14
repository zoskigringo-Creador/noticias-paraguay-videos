"""Imágenes de stock (Pexels, licencia libre) y tarjetas de respaldo."""
import math
import os
import random

import requests
from PIL import Image, ImageDraw

from config import PEXELS_URL

COLORES = [(20, 60, 130), (130, 30, 40), (25, 100, 70), (90, 50, 130), (150, 90, 20)]


def _tarjeta(ruta, i):
    c = COLORES[i % len(COLORES)]
    im = Image.new("RGB", (1080, 1920), c)
    d = ImageDraw.Draw(im)
    for k in range(0, 1920, 8):
        f = k / 1920
        d.line([(0, k), (1080, k)], fill=(int(c[0] * (1 - f * .6)), int(c[1] * (1 - f * .6)), int(c[2] * (1 - f * .6))))
    im.save(ruta, quality=90)
    return ruta


def _pixabay(q, key):
    """Devuelve lista de (id, url) de fotos verticales de Pixabay."""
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


def buscar(consultas, carpeta, cantidad):
    os.makedirs(carpeta, exist_ok=True)
    kpix = os.getenv("PIXABAY_API_KEY")
    kpex = os.getenv("PEXELS_API_KEY")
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
                data = requests.get(url, timeout=40).content
                p = os.path.join(carpeta, f"img{len(rutas)}.jpg")
                open(p, "wb").write(data)
                Image.open(p).verify()
                rutas.append(p)
                break
            except Exception as e:
                print("   ! descarga imagen:", e)
    while len(rutas) < max(4, cantidad):
        rutas.append(_tarjeta(os.path.join(carpeta, f"tarjeta{len(rutas)}.jpg"), len(rutas)))
    return rutas[:cantidad] if len(rutas) > cantidad else rutas
