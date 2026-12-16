"""Pruebas de: quitar nombres de medios, imágenes de la nota, composición vertical."""
import os, sys, io
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ["GEMINI_API_KEY"] = "x"
import ia, noticias, imagenes
from PIL import Image

t = "La ANDE anunció cortes. Según ABC Color habrá lluvia el lunes. El dólar sube. Se espera calor. Mirá en Telefuturo el detalle. Y vos, ¿qué pensás? Seguinos."
r = ia._sin_medios(t)
print(r)
for m in ["ABC", "Última Hora", "La Nación", "Telefuturo"]:
    assert m not in r, m
assert "ANDE" in r and "dólar" in r

html = """<html><head><meta property="og:image" content="https://cdn.x/foto1.jpg?auth=1"></head><body><article>
<img src="/logo.png"><img srcset="/a-400.jpg 400w, /a-1200.jpg 1200w" width="800"><img data-src="https://cdn.x/foto2.jpg"><img src="/icons/share.png"></article></body></html>"""
with mock.patch.object(noticias, "_get", lambda u, timeout=20: html):
    urls = noticias.imagenes_articulo("https://x.py/nota")
print(urls)
assert urls[0].endswith("foto1.jpg?auth=1") and any("a-1200" in u for u in urls) and any("foto2" in u for u in urls)
assert not any("logo" in u or "share" in u for u in urls)

for size in [(1600, 900), (900, 1600), (3000, 600), (1000, 1000)]:
    im = imagenes.componer_vertical(Image.new("RGB", size, (200, 50, 50)))
    assert im.size == (1080, 1920), im.size

def fake_get(url, timeout=30, headers=None):
    b = io.BytesIO(); Image.effect_noise((1400, 900), 80).convert("RGB").save(b, "JPEG", quality=95)
    class R: status_code = 200; content = b.getvalue()
    return R
import tempfile
with mock.patch.object(imagenes.requests, "get", fake_get), \
     mock.patch.object(noticias, "imagenes_articulo", lambda u, m=8: ["https://a/1.jpg", "https://a/2.jpg"]):
    d = tempfile.mkdtemp()
    rutas = imagenes.de_la_nota("https://x.py/n", d, 5)
    print(rutas)
    assert len(rutas) >= 1
print("OK extras")

# --- visión: filtra y ordena; si falla devuelve None
import base64
with mock.patch.object(ia, "_gemini", lambda partes, **k: {"validas": [2, 0, 0, 9]}):
    assert ia.curar_imagenes("t", "g", [("a", b"x"), ("b", b"x"), ("c", b"x")]) == [2, 0]
with mock.patch.object(ia, "_gemini", lambda partes, **k: (_ for _ in ()).throw(RuntimeError("x"))):
    assert ia.curar_imagenes("t", "g", [("a", b"x")]) is None
import tempfile
d = tempfile.mkdtemp()
rutas = []
for i in range(3):
    p = os.path.join(d, f"{i}.jpg"); Image.new("RGB", (1080, 1920), (i * 50, 9, 9)).save(p); rutas.append(p)
with mock.patch.object(ia, "curar_imagenes", lambda t, g, c: [1]):
    assert imagenes._curar("t", "g", rutas, ia) == [rutas[1]]
    assert imagenes._curar_estricto("t", "g", rutas, ia) == [rutas[1]]
with mock.patch.object(ia, "curar_imagenes", lambda t, g, c: None):
    assert imagenes._curar("t", "g", rutas, ia) == rutas        # nota/wiki: confiar
    assert imagenes._curar_estricto("t", "g", rutas, ia) == []  # stock: mejor ninguna
# Commons simulado
resp = {"query": {"pages": {"1": {"index": 1, "title": "File:Estadio.jpg", "imageinfo": [{"thumburl": "https://u/e.jpg", "mime": "image/jpeg", "width": 1280}]},
                            "2": {"index": 2, "title": "File:Logo club.png", "imageinfo": [{"thumburl": "https://u/l.png", "mime": "image/png", "width": 1280}]}}}}
class R:
    status_code = 200
    def json(self): return resp
with mock.patch.object(imagenes.requests, "get", lambda *a, **k: R()), \
     mock.patch.object(imagenes, "_descargar_imagen", lambda u, ref: Image.new("RGB", (1200, 800), (1, 2, 3))):
    w = imagenes.commons(["Estadio"], tempfile.mkdtemp(), 4)
    assert len(w) == 1, w
print("OK visión/commons")

todas = [{"titulo": "Emelec despide al entrenador argentino Ezequiel Medrán tras diez partidos", "url": "u1"},
         {"titulo": "Medrán dejó de ser el técnico de Emelec luego de diez partidos", "url": "u2"},
         {"titulo": "Senador de EEUU denuncia tortura contra migrantes", "url": "u3"}]
rel = noticias.relacionadas(todas[0], todas)
assert rel == ["u2"], rel
print("OK relacionadas")

bs = "https://grupovierci.brightspotcdn.com/dims4/default/abc123/2147483647/strip/true/crop/1280x721+0+67/resize/1000x563!/quality/90/?url=https%3A%2F%2Fk2-prod-grupo-vierci.s3.us-east-1.amazonaws.com%2Fbrightspot%2Fab%2Fcd%2Ffoto-ips.jpg"
logo = "https://grupovierci.brightspotcdn.com/dims4/default/abc/2147483647/strip/true/resize/200x50!/?url=https%3A%2F%2Fk2.s3.amazonaws.com%2Fassets%2Flogo-uh.png"
html2 = f'<html><head><meta property="og:image" content="{bs}"></head><body><article><img src="{logo}"></article></body></html>'
with mock.patch.object(noticias, "_get", lambda u, timeout=20: html2):
    u2 = noticias.imagenes_articulo("https://www.ultimahora.com/x")
assert u2 == [bs], u2
print("OK brightspot")
