"""Escenas animadas (motion graphics) para cuando faltan fotos buenas o para destacar una cifra clave.
Estilo: etiqueta HOY + sección, cifras grandes que suben contando, titulares que se arman línea por línea."""
import os
import re
import subprocess

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 940, 1920, 30
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUENTE = os.path.join(RAIZ, "assets", "fonts", "Poppins-Bold.ttf")
AMARILLO = (255, 212, 0)
BLANCO = (255, 255, 255)
NEGRO = (14, 14, 16)


def _f(tam):
    return ImageFont.truetype(FUENTE, tam)


def _suave(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _ajustar(draw, texto, ancho, tam, minimo=44):
    while tam > minimo and draw.textlength(texto, font=_f(tam)) > ancho:
        tam -= 4
    return _f(tam)


def _partir(texto, draw, fuente, ancho):
    lineas, actual = [], ""
    for p in texto.split():
        prueba = (actual + " " + p).strip()
        if draw.textlength(prueba, font=fuente) <= ancho or not actual:
            actual = prueba
        else:
            lineas.append(actual)
            actual = p
    if actual:
        lineas.append(actual)
    return lineas


def fondo(ruta_foto=None, color=(30, 12, 14)):
    """Fondo oscuro: la foto desenfocada y apagada si hay, o un degradado."""
    if ruta_foto and os.path.exists(ruta_foto):
        im = Image.open(ruta_foto).convert("RGB")
        w, h = im.size
        esc = max(W / w, H / h)
        im = im.resize((int(w * esc) + 1, int(h * esc) + 1), Image.BILINEAR)
        x, y = (im.width - W) // 2, (im.height - H) // 2
        im = im.crop((x, y, x + W, y + H)).filter(ImageFilter.GaussianBlur(22))
        return Image.eval(im, lambda v: int(v * 0.38))
    bg = Image.new("RGB", (W, H), NEGRO)
    d = ImageDraw.Draw(bg)
    for k in range(H):
        f = k / H
        d.line([(0, k), (W, k)], fill=tuple(int(NEGRO[i] + (color[i] - NEGRO[i]) * (1 - abs(f - .45) * 1.6)) if f < .95 else NEGRO[i] for i in range(3)))
    return bg


def _etiquetas(img, seccion, t):
    """HOY (arriba a la izquierda) y la sección en una pestaña amarilla."""
    d = ImageDraw.Draw(img)
    a = _suave(t / 0.4)
    x = int(-300 + 340 * a)
    d.text((x, 205), "HOY", font=_f(64), fill=BLANCO)
    if seccion:
        ft = _f(30)
        tw = d.textlength(seccion.upper(), font=ft)
        d.rectangle((x, 285, x + tw + 36, 332), fill=AMARILLO)
        d.text((x + 18, 288), seccion.upper(), font=ft, fill=NEGRO)


def _parse_valor(valor):
    m = re.search(r"\d[\d.,]*", valor)
    if not m:
        return None
    nucleo = m.group(0).rstrip(".,")
    pre, suf = valor[:m.start()], valor[m.start() + len(nucleo):]
    if re.fullmatch(r"\d{1,3}(\.\d{3})+|\d+", nucleo):
        return pre, int(nucleo.replace(".", "")), suf, "." in nucleo
    return None


def _fmt(n, miles):
    return f"{n:,}".replace(",", ".") if miles else str(n)


def _codificar(generador, dur, salida):
    n = int(round(dur * FPS))
    p = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
         "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p", salida],
        stdin=subprocess.PIPE)
    for i in range(n):
        p.stdin.write(generador(i / FPS, i / max(1, n - 1)).tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg falló al crear la escena")
    return salida


def escena_dato(valor, etiqueta, seccion, salida, dur=3.2, ruta_foto=None):
    bg = fondo(ruta_foto)
    parsed = _parse_valor(valor)
    medidor = ImageDraw.Draw(bg)
    fuente_num = _ajustar(medidor, valor, 960, 250)
    fuente_et = _ajustar(medidor, etiqueta.upper(), 960, 50, 34)

    def frame(t, u):
        img = bg.copy()
        _etiquetas(img, seccion, t)
        d = ImageDraw.Draw(img)
        a = _suave(t / 1.1)
        if parsed:
            pre, n, suf, miles = parsed
            txt = f"{pre}{_fmt(int(n * a), miles)}{suf}"
        else:
            txt = valor
        pop = 1 + 0.06 * max(0, 1 - abs(t - 1.1) * 5)     # pequeño rebote al llegar
        f = fuente_num if pop == 1 else ImageFont.truetype(FUENTE, int(fuente_num.size * pop))
        x = 60
        y = 800 - int(30 * (1 - _suave(t / 0.5)))
        alpha = _suave(t / 0.35)
        capa = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dc = ImageDraw.Draw(capa)
        dc.text((x + 6, y + 8), txt, font=f, fill=(0, 0, 0, int(150 * alpha)))
        dc.text((x, y), txt, font=f, fill=AMARILLO + (int(255 * alpha),))
        ya = y + f.size + 20
        dc.rectangle((x, ya - 4, x + int(220 * _suave((t - 0.3) / 0.5)), ya), fill=BLANCO + (int(255 * alpha),))
        lineas = _partir(etiqueta.upper(), d, fuente_et, 960)
        for k, ln in enumerate(lineas[:3]):
            aa = _suave((t - 0.45 - 0.12 * k) / 0.4)
            dc.text((x, ya + 24 + k * (fuente_et.size + 8) + int(24 * (1 - aa))), ln, font=fuente_et, fill=BLANCO + (int(255 * aa),))
        img.paste(capa, (0, 0), capa)
        return img
    return _codificar(frame, dur, salida)


def escena_frase(frases, seccion, salida, dur=3.4, ruta_foto=None):
    """Titulares que se arman línea por línea; la última queda resaltada en una pestaña amarilla."""
    bg = fondo(ruta_foto)
    medidor = ImageDraw.Draw(bg)
    fuente = _f(72)
    bloques = []
    for k, fr in enumerate(frases[:3]):
        lineas = _partir(fr.upper(), medidor, fuente, 880)[:3]
        bloques.append((lineas, k == len(frases[:3]) - 1))

    def frame(t, u):
        img = bg.copy()
        _etiquetas(img, seccion, t)
        capa = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dc = ImageDraw.Draw(capa)
        n_lin = sum(len(b[0]) for b in bloques)
        y = 880 - (n_lin * 94) // 2
        paso = 0
        for lineas, resaltada in bloques:
            for ln in lineas:
                a = _suave((t - 0.25 - 0.45 * paso) / 0.35)
                paso += 1
                if a <= 0:
                    y += 94
                    continue
                yy = y + int(34 * (1 - a))
                tw = dc.textlength(ln, font=fuente)
                if resaltada:
                    dc.rectangle((50, yy + 4, 50 + tw + 40, yy + 90), fill=AMARILLO + (int(255 * a),))
                    dc.text((70, yy), ln, font=fuente, fill=NEGRO + (int(255 * a),))
                else:
                    dc.text((76, yy + 5), ln, font=fuente, fill=(0, 0, 0, int(140 * a)))
                    dc.text((70, yy), ln, font=fuente, fill=BLANCO + (int(255 * a),))
                y += 94
        img.paste(capa, (0, 0), capa)
        return img
    return _codificar(frame, dur, salida)


def construir(g, carpeta, fotos, max_escenas=3):
    """Arma las escenas de una nota a partir de lo que devolvió el guionista. Devuelve lista de (ruta, duración)."""
    os.makedirs(carpeta, exist_ok=True)
    seccion = (g.get("seccion") or "").strip()[:18]
    ref = next((f for f in fotos if not os.path.basename(f).startswith("tarjeta")), None)
    out = []
    for k, d in enumerate((g.get("datos") or [])[:2]):
        try:
            v, e = str(d.get("valor", "")).strip(), str(d.get("etiqueta", "")).strip()
            if v and e and len(v) <= 14:
                s = os.path.join(carpeta, f"dato{k}.mp4")
                escena_dato(v, e, seccion, s, 3.2, ref)
                out.append((s, 3.2))
        except Exception as ex:
            print("   ! escena de dato:", type(ex).__name__, ex)
    frases = [str(x).strip() for x in (g.get("frases") or []) if str(x).strip()]
    if frases and (len(fotos) < 4 or not out):
        try:
            s = os.path.join(carpeta, "frases.mp4")
            escena_frase(frases, seccion, s, 3.6, ref)
            out.insert(0, (s, 3.6))
        except Exception as ex:
            print("   ! escena de frases:", type(ex).__name__, ex)
    return out[:max_escenas]
