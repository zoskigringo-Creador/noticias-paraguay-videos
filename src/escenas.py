"""Escenas animadas (motion graphics) para cuando faltan fotos buenas o para destacar una cifra clave.
Estilo: etiqueta HOY + sección, cifras grandes que suben contando, titulares que se arman línea por línea."""
import os
import re
import subprocess

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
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
        im = im.crop((x, y, x + W, y + H))
        return Image.eval(im, lambda v: int(v * 0.62))      # la foto sigue a la vista, solo apenas más oscura
    bg = Image.new("RGB", (W, H), NEGRO)
    d = ImageDraw.Draw(bg)
    for k in range(H):
        f = k / H
        d.line([(0, k), (W, k)], fill=tuple(int(NEGRO[i] + (color[i] - NEGRO[i]) * (1 - abs(f - .45) * 1.6)) if f < .95 else NEGRO[i] for i in range(3)))
    return bg


def _etiquetas(img, seccion, t):
    return    # sin marca "HOY" ni etiquetas: el canal usa solo su marca de agua


def _panel(img, caja, t, alfa=0.78, radio=34):
    """Tarjeta redondeada translúcida donde van los datos; entra con un pequeño deslizamiento."""
    x0, y0, x1, y1 = caja
    a = _suave(t / 0.45)
    desp = int(40 * (1 - a))
    capa = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    d.rounded_rectangle((x0, y0 + desp, x1, y1 + desp), radio, fill=(12, 12, 14, int(255 * alfa * a)))
    d.rounded_rectangle((x0, y0 + desp, x0 + 12, y1 + desp), 6, fill=AMARILLO + (int(255 * a),))
    img.paste(capa, (0, 0), capa)
    return desp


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
    """Cifra clave en una tarjeta compacta y centrada sobre la foto (no tapa la pantalla)."""
    bg = fondo(ruta_foto)
    parsed = _parse_valor(valor)
    medidor = ImageDraw.Draw(bg)
    ANCHO = 780
    fuente_num = _ajustar(medidor, valor, ANCHO, 170, 70)
    fuente_et = _ajustar(medidor, etiqueta.upper(), ANCHO, 42, 30)
    lineas = _partir(etiqueta.upper(), medidor, fuente_et, ANCHO)[:3]
    alto = 70 + fuente_num.size + 40 + len(lineas) * (fuente_et.size + 10) + 40
    y0 = 760 - alto // 2
    caja = (90, y0, 990, y0 + alto)

    def frame(t, u):
        img = bg.copy()
        desp = _panel(img, caja, t, 0.80)
        a = _suave((t - 0.15) / 1.0)
        if parsed:
            pre, n, suf, miles = parsed
            txt = f"{pre}{_fmt(int(n * a), miles)}{suf}"
        else:
            txt = valor
        al = _suave((t - 0.1) / 0.35)
        capa = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dc = ImageDraw.Draw(capa)
        x = 150
        y = y0 + 40 + desp
        dc.text((x, y), txt, font=fuente_num, fill=AMARILLO + (int(255 * al),))
        ya = y + fuente_num.size + 28
        dc.rectangle((x, ya, x + int(200 * _suave((t - 0.3) / 0.5)), ya + 5), fill=BLANCO + (int(255 * al),))
        for k, ln in enumerate(lineas):
            aa = _suave((t - 0.45 - 0.12 * k) / 0.4)
            dc.text((x, ya + 22 + k * (fuente_et.size + 10) + int(18 * (1 - aa))), ln, font=fuente_et, fill=BLANCO + (int(255 * aa),))
        img.paste(capa, (0, 0), capa)
        return img
    return _codificar(frame, dur, salida)


def escena_frase(frases, seccion, salida, dur=3.4, ruta_foto=None):
    """Titulares en una tarjeta centrada que se arman línea por línea; la última queda resaltada."""
    bg = fondo(ruta_foto)
    medidor = ImageDraw.Draw(bg)
    fuente = _f(58)
    PASO = 78
    bloques = []
    for k, fr in enumerate(frases[:3]):
        bloques.append((_partir(fr.upper(), medidor, fuente, 780)[:2], k == len(frases[:3]) - 1))
    n_lin = sum(len(b[0]) for b in bloques)
    alto = 80 + n_lin * PASO
    y0 = 760 - alto // 2
    caja = (90, y0, 990, y0 + alto)

    def frame(t, u):
        img = bg.copy()
        desp = _panel(img, caja, t, 0.80)
        capa = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dc = ImageDraw.Draw(capa)
        y = y0 + 40 + desp
        paso = 0
        for lineas, resaltada in bloques:
            for ln in lineas:
                a = _suave((t - 0.3 - 0.4 * paso) / 0.35)
                paso += 1
                if a > 0:
                    yy = y + int(26 * (1 - a))
                    tw = dc.textlength(ln, font=fuente)
                    if resaltada:
                        dc.rectangle((142, yy + 4, 142 + tw + 28, yy + PASO - 6), fill=AMARILLO + (int(255 * a),))
                        dc.text((156, yy), ln, font=fuente, fill=NEGRO + (int(255 * a),))
                    else:
                        dc.text((156, yy), ln, font=fuente, fill=BLANCO + (int(255 * a),))
                y += PASO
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
