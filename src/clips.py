"""Clips de video de la propia nota: se toman unos segundos buenos (aprobados por la visión), sin su audio, en vertical."""
import json
import os
import re
import subprocess

import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

import noticias

W, H, FPS = 1080, 1920, 30
MAX_SEG = 6.0          # segundos máximos de clip en el video
MIN_SEG = 2.5


def videos_de_la_nota(url):
    """URLs de video de la nota: mp4/m3u8 directos (og:video, <video>, JSON-LD) y YouTube embebido."""
    html = noticias._get(url)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    directos, yt = [], []

    def add(lista, u):
        if u:
            u = urljoin(url, u.strip())
            if u.startswith("http") and u not in lista:
                lista.append(u)

    for prop in ("og:video", "og:video:url", "og:video:secure_url", "twitter:player:stream"):
        for m in soup.find_all("meta", attrs={"property": prop}) + soup.find_all("meta", attrs={"name": prop}):
            c = m.get("content", "")
            (directos if re.search(r"\.(mp4|m3u8|webm)(\?|$)", c) else yt if "youtu" in c else directos).append(urljoin(url, c)) if c else None
    for v in soup.find_all(["video", "source"]):
        add(directos, v.get("src"))
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(sc.string or "")
        except Exception:
            continue
        for x in (d if isinstance(d, list) else [d]):
            if isinstance(x, dict) and x.get("@type") == "VideoObject":
                add(directos, x.get("contentUrl"))
    for f in soup.find_all("iframe"):
        m = re.search(r"youtube(?:-nocookie)?\.com/embed/([\w-]{11})", f.get("src") or f.get("data-src") or "")
        if m:
            add(yt, f"https://www.youtube.com/watch?v={m.group(1)}")
    for m in re.finditer(r"https?://[^\"'\s]+\.(?:mp4|m3u8)[^\"'\s]*", html):
        add(directos, m.group(0).replace("\\/", "/"))
    directos = [u for u in directos if not re.search(r"(^|[/_.=-])(ads?|publicidad|banner|preroll)([/_.=?&-]|$)", u.split("//", 1)[-1], re.I)]
    return directos[:3] + yt[:1]


def _bajar(u, destino):
    """Baja hasta ~45 s de video (en baja o media calidad) a `destino`. True si quedó un archivo usable."""
    try:
        if "youtube.com" in u or "youtu.be" in u:
            r = subprocess.run(["yt-dlp", "-q", "--no-playlist", "-f", "best[height<=720][ext=mp4]/best[height<=720]",
                                "--download-sections", "*0-45", "-o", destino, u], capture_output=True, text=True, timeout=120)
            return r.returncode == 0 and os.path.exists(destino)
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-t", "45", "-i", u, "-an", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "20", "-vf", "scale='min(1280,iw)':-2", destino], capture_output=True, text=True, timeout=150)
        return r.returncode == 0 and os.path.exists(destino)
    except Exception as e:
        print("   ! clip (descarga):", type(e).__name__, str(e)[:120])
        return False


def _info(ruta):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                        "-of", "json", ruta], capture_output=True, text=True)
    d = json.loads(r.stdout or "{}")
    return int(d["streams"][0]["width"]), int(d["streams"][0]["height"]), float(d["format"]["duration"])


def _vertical(src, ini, dur, salida, w, h):
    """Corta [ini, ini+dur] y lo deja 1080x1920 sin audio: vertical a pantalla completa, o apaisado sobre su propio fondo desenfocado."""
    if h / w >= 1.6:
        vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    else:
        vf = (f"split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=30,eq=brightness=-0.25[f];"
              f"[b]scale={W}:-2:flags=lanczos[g];[f][g]overlay=0:(H-h)/2")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{ini:.2f}", "-t", f"{dur:.2f}", "-i", src, "-an", "-vf",
                    vf + f",fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", salida],
                   check=True, capture_output=True)


CUADROS_OK = []      # cuadros aprobados por la visión del último clip (sirven como fotos si la nota no tiene ninguna)


def buscar(url_nota, titulo, guion, carpeta, ia, imagenes):
    """Devuelve la ruta de un clip vertical aprobado por la visión, o None. Nunca rompe el video: ante cualquier problema, None."""
    del CUADROS_OK[:]
    os.makedirs(carpeta, exist_ok=True)
    try:
        urls = videos_de_la_nota(url_nota)
    except Exception as e:
        print("   ! clips (leer nota):", e)
        return None
    print(f"   videos candidatos en la nota: {len(urls)}")
    for k, u in enumerate(urls):
        crudo = os.path.join(carpeta, f"crudo{k}.mp4")
        if not _bajar(u, crudo):
            print("   ! no pude bajar el video:", u[:90])
            continue
        try:
            w, h, dur = _info(crudo)
            if min(w, h) < 480 or dur < MIN_SEG:
                print(f"   clip descartado por tamaño/duración ({w}x{h}, {dur:.1f}s)")
                continue
            tiempos = [t for t in range(1, int(min(dur, 45)) - 1, 2)]
            cuadros = []
            for t in tiempos:
                p = os.path.join(carpeta, f"c{k}_{t}.jpg")
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t), "-i", crudo, "-frames:v", "1", p], capture_output=True)
                if os.path.exists(p):
                    cuadros.append((t, p))
            if not cuadros:
                continue
            ok = ia.curar_imagenes(titulo, guion, [(p, imagenes._miniatura(p)) for _, p in cuadros]) or []
            buenos = sorted(cuadros[i][0] for i in set(ok))
            # tramo continuo de cuadros aprobados (cada uno cubre ~2 s)
            mejor, tramo = [], []
            for t in buenos:
                if tramo and t - tramo[-1] <= 2:
                    tramo.append(t)
                else:
                    tramo = [t]
                if len(tramo) > len(mejor):
                    mejor = list(tramo)
            if not mejor:
                print("   clip: la visión no aprobó ningún tramo")
                continue
            ini = max(0.0, mejor[0] - 0.5)
            d = min(MAX_SEG, (mejor[-1] - mejor[0]) + 2.0, dur - ini)
            if d < MIN_SEG:
                print(f"   clip: tramo aprobado muy corto ({d:.1f}s)")
                continue
            CUADROS_OK.extend(cuadros[i][1] for i in sorted(set(ok)))
            salida = os.path.join(carpeta, "clip0.mp4")
            _vertical(crudo, ini, d, salida, w, h)
            print(f"   clip aprobado: {d:.1f}s desde {ini:.1f}s de {u[:70]}")
            return salida
        except Exception as e:
            print("   ! clip:", type(e).__name__, str(e)[:160])
    return None


def stock(consultas, carpeta, cantidad=2, dur=5.0):
    """Clips de stock (Pixabay o Pexels, gratis) para ilustrar la ESCENA cuando la nota casi no trae material. Devuelve rutas mp4 verticales sin audio."""
    kpix, kpex = os.getenv("PIXABAY_API_KEY", "").strip(), os.getenv("PEXELS_API_KEY", "").strip()
    os.makedirs(carpeta, exist_ok=True)
    salidas, usados = [], set()
    for q in consultas:
        if len(salidas) >= cantidad or not (kpix or kpex):
            break
        cand = []                      # (id, url del mp4)
        try:
            if kpix:
                r = requests.get("https://pixabay.com/api/videos/", params={"key": kpix, "q": q, "per_page": 8, "safesearch": "true"}, timeout=25)
                for h in r.json().get("hits", []):
                    v = h["videos"].get("medium") or h["videos"].get("small") or {}
                    if v.get("url") and 4 <= h.get("duration", 0) <= 60:
                        cand.append((f"px{h['id']}", v["url"]))
            else:
                r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": kpex},
                                 params={"query": q, "per_page": 8, "orientation": "portrait"}, timeout=25)
                for h in r.json().get("videos", []):
                    fs = [f for f in h.get("video_files", []) if f.get("file_type") == "video/mp4" and 540 <= (f.get("width") or 0) <= 1280]
                    if fs and 4 <= h.get("duration", 0) <= 60:
                        cand.append((f"pe{h['id']}", fs[0]["link"]))
        except Exception as e:
            print("   ! stock video (búsqueda):", type(e).__name__, str(e)[:100])
            continue
        for idv, u in cand:
            if idv in usados or len(salidas) >= cantidad:
                continue
            usados.add(idv)
            crudo = os.path.join(carpeta, f"stock_{idv}.mp4")
            try:
                r = requests.get(u, timeout=60, headers=noticias.UA)
                if r.status_code != 200:
                    continue
                open(crudo, "wb").write(r.content)
                w, h, d = _info(crudo)
                ini = max(0.0, min(1.0, d - dur - 0.2))
                salida = os.path.join(carpeta, f"clip_stock{len(salidas)}.mp4")
                _vertical(crudo, ini, min(dur, d - ini - 0.1), salida, w, h)
                print(f"   clip de stock: {q!r} ({dur:.0f}s)")
                salidas.append(salida)
            except Exception as e:
                print("   ! stock video:", type(e).__name__, str(e)[:100])
    return salidas
