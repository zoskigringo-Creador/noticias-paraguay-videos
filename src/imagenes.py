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


def buscar(consultas, carpeta, cantidad):
    os.makedirs(carpeta, exist_ok=True)
    key = os.getenv("PEXELS_API_KEY")
    rutas, usados = [], set()
    for q in consultas + ["city street latin america", "news broadcast studio"]:
        if len(rutas) >= cantidad or not key:
            break
        try:
            r = requests.get(PEXELS_URL, headers={"Authorization": key},
                             params={"query": q, "orientation": "portrait", "per_page": 8, "size": "medium"}, timeout=25)
            fotos = r.json().get("photos", []) if r.status_code == 200 else []
        except Exception as e:
            print("   ! Pexels:", e); fotos = []
        random.shuffle(fotos)
        for f in fotos:
            if f["id"] in usados:
                continue
            usados.add(f["id"])
            try:
                data = requests.get(f["src"].get("large2x") or f["src"]["large"], timeout=40).content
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
