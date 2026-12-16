"""Arma el video vertical 1080x1920: fotos con movimiento suave, degradados, subtítulos con estilo y voz."""
import os
import subprocess

from PIL import Image

W, H, FPS = 1080, 1920, 30
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUENTES_DIR = os.path.join(RAIZ, "assets", "fonts")
AMARILLO = "&H0000D4FF&"       # #FFD400 en formato ASS (BGR)
ESCALA = 3                     # se agranda la foto antes del zoom: evita el "temblor" por redondeo de píxeles


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg falló:\n" + " ".join(cmd) + "\n" + r.stderr[-1500:])
    return r


def duracion(archivo):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", archivo],
        capture_output=True, text=True)
    return float(r.stdout.strip())


def _t(seg):
    seg = max(0.0, seg)
    h = int(seg // 3600)
    m = int((seg % 3600) // 60)
    s = seg % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _limpiar(txt):
    return txt.replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def crear_degradado(ruta):
    """Capa con sombra suave abajo (para leer los subtítulos) y arriba (para el titular)."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    px = im.load()
    for y in range(H):
        a = 0.0
        if y > H * 0.42:                         # abajo: de 0 a 78 % de negro
            f = (y - H * 0.42) / (H * 0.58)
            a = max(a, 0.78 * (f ** 1.4))
        if y < H * 0.24:                         # arriba: 55 % a 0
            f = 1 - y / (H * 0.24)
            a = max(a, 0.55 * (f ** 1.6))
        if a > 0:
            v = int(255 * min(a, 1))
            for x in range(W):
                px[x, y] = (0, 0, 0, v)
    im.save(ruta)


def _partir_titular(tit, ancho=18, max_lineas=3):
    palabras, lineas, actual = tit.split(), [], ""
    for p in palabras:
        if len(actual) + len(p) + 1 > ancho and actual:
            lineas.append(actual)
            actual = p
        else:
            actual = (actual + " " + p).strip()
    if actual:
        lineas.append(actual)
    if len(lineas) > max_lineas:
        lineas = lineas[:max_lineas - 1] + [" ".join(lineas[max_lineas - 1:])]
    return "\\N".join(lineas)


def crear_ass(palabras, titulo, dur, ruta):
    """palabras: lista de (texto, inicio_seg, fin_seg)."""
    enc = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Sub,Poppins,80,&H00FFFFFF,&H00FFFFFF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,7,3,2,90,90,610,1
Style: Titulo,Poppins,64,&H00FFFFFF,&H00FFFFFF,&H00101010,&H00101010,-1,0,0,0,100,100,0,0,1,6,3,8,90,90,170,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    ev = []
    # Titular arriba (primeros 4,5 s): palabra final clave en amarillo
    tit = _limpiar(titulo).upper()
    ev.append(f"Dialogue: 1,{_t(0.15)},{_t(min(4.6, dur))},Titulo,,0,0,0,,{{\\fad(220,320)}}{_partir_titular(tit)}")

    # Subtítulos: grupos cortos de 2-3 palabras, una sola línea cuando se puede
    grupos, g = [], []
    for p in palabras:
        g.append(p)
        fin_frase = p[0].rstrip().endswith((".", ",", "?", "!", ":", ";"))
        largo = sum(len(x[0]) + 1 for x in g)
        if largo >= 17 or len(g) >= 3 or (fin_frase and len(g) >= 2):
            grupos.append(g)
            g = []
    if g:
        grupos.append(g)

    for gi, grupo in enumerate(grupos):
        for i, (txt, ini, fin) in enumerate(grupo):
            fin_real = grupo[i + 1][1] if i + 1 < len(grupo) else (
                grupos[gi + 1][0][1] if gi + 1 < len(grupos) else fin + 0.3)
            partes = []
            for j, (t2, _, _) in enumerate(grupo):
                t2 = _limpiar(t2).upper().strip(".,;:¡!¿?\"")
                if j == i:
                    partes.append("{\\c" + AMARILLO + "\\fscx100\\fscy100\\t(0,110,\\fscx112\\fscy112)\\t(110,220,\\fscx100\\fscy100)}" + t2 + "{\\r}")
                else:
                    partes.append(t2)
            ev.append(f"Dialogue: 2,{_t(ini)},{_t(fin_real)},Sub,,0,0,0,,{{\\fad(40,0)}}{' '.join(partes)}")

    with open(ruta, "w", encoding="utf-8") as f:
        f.write(enc + "\n".join(ev) + "\n")


def _segmento(img, dur, salida, i):
    """Movimiento suave (varias variantes) sobre la foto ya compuesta en vertical."""
    frames = max(1, int(round(dur * FPS)))
    variante = i % 4
    zmax = 0.06
    if variante == 0:      # acercar al centro
        z = f"1+{zmax}*on/{frames}"
        x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif variante == 1:    # alejar
        z = f"{1+zmax}-{zmax}*on/{frames}"
        x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif variante == 2:    # acercar mientras se desplaza hacia arriba
        z = f"1.03+{zmax*0.6}*on/{frames}"
        x, y = "iw/2-(iw/zoom/2)", f"(ih-ih/zoom)*(1-on/{frames})"
    else:                  # acercar mientras se desplaza hacia abajo
        z = f"1.03+{zmax*0.6}*on/{frames}"
        x, y = "iw/2-(iw/zoom/2)", f"(ih-ih/zoom)*(on/{frames})"
    vf = (
        f"scale={W*ESCALA}:{H*ESCALA}:flags=lanczos,"
        f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={FPS},"
        "format=yuv420p"
    )
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", img, "-vf", vf,
          "-frames:v", str(frames), "-r", str(FPS), "-c:v", "libx264",
          "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", salida])


TRANSICIONES = ["fade", "smoothleft", "fade", "smoothup", "fade", "smoothright", "dissolve", "smoothdown"]


def _unir_con_transiciones(segs, tr, salida):
    """Une los clips con transiciones suaves (xfade) en una sola pasada de codificación."""
    if len(segs) == 1:
        _run(["ffmpeg", "-y", "-loglevel", "error", "-i", segs[0], "-c", "copy", salida])
        return
    largos = [duracion(x) for x in segs]
    entradas, filtros, acum = [], [], largos[0]
    prev = "0:v"
    for k in range(1, len(segs)):
        tipo = "fade" if segs[k].endswith(("dato0.mp4", "dato1.mp4", "frases.mp4")) else TRANSICIONES[(k - 1) % len(TRANSICIONES)]
        off = max(0.0, acum - tr)
        out = f"v{k}"
        filtros.append(f"[{prev}][{k}:v]xfade=transition={tipo}:duration={tr}:offset={off:.3f}[{out}]")
        prev = out
        acum = acum + largos[k] - tr
    for x in segs:
        entradas += ["-i", x]
    _run(["ffmpeg", "-y", "-loglevel", "error", *entradas, "-filter_complex", ";".join(filtros), "-map", f"[{prev}]",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", "-r", str(FPS), salida])


def render(audio, palabras, imagenes, titulo, salida, carpeta_tmp, seg_por_foto=6.5, escenas=()):
    """`escenas`: lista de (mp4, duración) de motion graphics que se intercalan entre las fotos."""
    os.makedirs(carpeta_tmp, exist_ok=True)
    dur = duracion(audio) + 0.4
    t_esc = sum(d for _, d in escenas)
    if t_esc > dur * 0.45:                       # que las escenas no se coman el video
        escenas, t_esc = escenas[:1], escenas[0][1] if escenas else 0
    dur_fotos = dur - t_esc
    # si hay pocas fotos se repiten (con otro movimiento) para que el ritmo no sea lento
    n_seg = max(len(imagenes), min(10, round(dur_fotos / seg_por_foto)))
    secuencia = [imagenes[k % len(imagenes)] for k in range(n_seg)]
    por_img = dur_fotos / n_seg
    TR = 0.4                                     # duración de cada transición
    segs = []
    for i, img in enumerate(secuencia):
        sg = os.path.join(carpeta_tmp, f"seg{i}.mp4")
        _segmento(img, por_img + TR, sg, i)
        segs.append(sg)
    # intercalar: primera escena tras la 1ª foto (el gancho es la foto), las demás repartidas
    for k, (ruta, _) in enumerate(escenas):
        pos = min(len(segs), 1 + k * max(1, len(segs) // max(1, len(escenas))))
        segs.insert(pos + k, ruta)
    base = os.path.join(carpeta_tmp, "base.mp4")
    _unir_con_transiciones(segs, TR, base)

    ass = os.path.join(carpeta_tmp, "subs.ass")
    crear_ass(palabras, titulo, dur, ass)
    grad = os.path.join(carpeta_tmp, "degradado.png")
    crear_degradado(grad)

    marca = os.path.join(RAIZ, "assets", "marca.png")
    entradas = ["-i", base, "-i", grad, "-i", audio]
    if os.path.exists(marca):      # marca de agua del canal (assets/marca.png, PNG transparente)
        entradas += ["-i", marca]
        fc = (f"[0:v][1:v]overlay=0:0[a];[a][3:v]overlay=x=44:y=64:format=auto[b];"
              f"[b]ass=filename='{ass}':fontsdir='{FUENTES_DIR}'[v]")
    else:
        fc = f"[0:v][1:v]overlay=0:0,ass=filename='{ass}':fontsdir='{FUENTES_DIR}'[v]"
    _run(["ffmpeg", "-y", "-loglevel", "error", *entradas,
          "-filter_complex", fc, "-map", "[v]", "-map", "2:a",
          "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-profile:v", "high", "-level", "4.2",
          "-maxrate", "16M", "-bufsize", "32M", "-pix_fmt", "yuv420p", "-r", str(FPS),
          "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
          "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest",
          "-movflags", "+faststart", salida])
    return salida
