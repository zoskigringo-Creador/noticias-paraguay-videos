"""Publicaciones de redes (Instagram) que los diarios incrustan en la nota: texto, foto y video de esa publicación.
Solo usa la página pública de 'embed' que Instagram ofrece para incrustar (sin iniciar sesión). Todo es opcional:
si Instagram no responde, la nota se arma igual con lo que traen los diarios."""
import html as _html
import json
import os
import re

import requests
from bs4 import BeautifulSoup

import noticias

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
_PERMA = re.compile(r"https?://(?:www\.)?instagram\.com/(?:[\w.]+/)?(p|reel|reels|tv)/([\w-]+)", re.I)


def publicaciones_de_la_nota(url, maximo=2):
    """Enlaces a publicaciones de Instagram incrustadas en la nota: [(permalink, tipo)]."""
    h = noticias._get(url) or ""
    vistos, out = set(), []
    for m in _PERMA.finditer(h.replace("\\/", "/")):
        tipo, cod = m.group(1).lower(), m.group(2)
        if cod in vistos:
            continue
        vistos.add(cod)
        out.append((f"https://www.instagram.com/{'reel' if tipo.startswith('reel') else 'p'}/{cod}/", tipo))
        if len(out) >= maximo:
            break
    return out


def leer_publicacion(permalink):
    """{"usuario", "texto", "imagen", "video"} de la publicación (lo que haya), o None."""
    try:
        r = requests.get(permalink.rstrip("/") + "/embed/captioned/", headers=UA, timeout=20)
        if r.status_code != 200 or len(r.text) < 500:
            return None
        t = r.text
        soup = BeautifulSoup(t, "html.parser")
        usuario = (soup.select_one(".UsernameText") or soup.select_one(".Username") or soup.select_one("a.Username"))
        usuario = usuario.get_text(strip=True) if usuario else ""
        cap = soup.select_one(".Caption")
        texto = ""
        if cap:
            for x in cap.select(".CaptionUsername, .CaptionComments, .Username"):
                x.decompose()
            texto = re.sub(r"\s+", " ", cap.get_text(" ", strip=True))
        img = soup.select_one("img.EmbeddedMediaImage")
        imagen = _html.unescape(img["src"]) if img and img.get("src") else ""
        video = ""
        m = re.search(r'"video_url"\s*:\s*"([^"]+)"', t)
        if m:
            try:
                video = json.loads('"' + m.group(1) + '"')
            except Exception:
                video = m.group(1).replace("\\/", "/")
        if not (texto or imagen or video):
            return None
        return {"usuario": usuario.lstrip("@"), "texto": texto[:1200], "imagen": imagen, "video": video, "url": permalink}
    except Exception as e:
        print("   ! redes:", type(e).__name__, str(e)[:100])
        return None


def bajar(url, destino):
    try:
        r = requests.get(url, headers=UA, timeout=60)
        if r.status_code == 200 and len(r.content) > 2000:
            with open(destino, "wb") as f:
                f.write(r.content)
            return True
    except Exception:
        pass
    return False
