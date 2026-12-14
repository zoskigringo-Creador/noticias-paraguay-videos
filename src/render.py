"""Arma el video vertical 1080x1920: imágenes con zoom, subtítulos animados y voz."""
import math
import os
import subprocess

from config import NOMBRE_CANAL

W, H, FPS = 1080, 1920, 30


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
    """Segundos -> formato de tiempo ASS (h:mm:ss.cc)."""
    seg = max(0.0, seg)
    h = int(seg // 3600)
    m = int((seg % 3600) // 60)
    s = seg % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _limpiar(txt):
    return txt.replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def crear_ass(palabras, titulo, fuente, dur, ruta):
    """palabras: lista de (texto, inicio_seg, fin_seg). Subtítulos de 2-4 palabras
    con la palabra activa resaltada en amarillo."""
    enc = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Sub,DejaVu Sans,74,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,7,3,2,60,60,520,1
Style: Banner,DejaVu Sans,44,&H00FFFFFF,&H00FFFFFF,&H002222C8,&H002222C8,-1,0,0,0,100,100,2,0,3,14,0,8,40,40,110,1
Style: Titulo,DejaVu Sans,62,&H00FFFFFF,&H00FFFFFF,&HC8000000,&HC8000000,-1,0,0,0,100,100,0,0,3,22,0,8,50,50,260,1
Style: Fuente,DejaVu Sans,40,&H00FFFFFF,&H00FFFFFF,&HB4000000,&HB4000000,0,0,0,0,100,100,0,0,3,14,0,2,40,40,160,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    ev = []
    ev.append(f"Dialogue: 0,{_t(0)},{_t(dur)},Banner,,0,0,0,,{_limpiar(NOMBRE_CANAL)}")

    # Titular grande los primeros 4 segundos (cortado a 2 líneas)
    tit = _limpiar(titulo)
    if len(tit) > 34:
        corte = tit.rfind(" ", 0, 34)
        corte = corte if corte > 10 else 34
        tit = tit[:corte] + "\\N" + tit[corte:].strip()
    ev.append(f"Dialogue: 1,{_t(0.2)},{_t(min(4.2, dur))},Titulo,,0,0,0,,{{\\fad(200,300)}}{tit}")

    # Subtítulos por grupos de palabras
    grupos, g = [], []
    for p in palabras:
        g.append(p)
        fin_frase = p[0].rstrip().endswith((".", ",", "?", "!", ":", ";"))
        largo = sum(len(x[0]) + 1 for x in g)
        if largo >= 20 or len(g) >= 4 or (fin_frase and len(g) >= 2):
            grupos.append(g)
            g = []
    if g:
        grupos.append(g)

    for gi, grupo in enumerate(grupos):
        for i, (txt, ini, fin) in enumerate(grupo):
            # cada palabra resaltada hasta que empieza la siguiente
            fin_real = grupo[i + 1][1] if i + 1 < len(grupo) else (
                grupos[gi + 1][0][1] if gi + 1 < len(grupos) else fin + 0.3)
            partes = []
            for j, (t2, _, _) in enumerate(grupo):
                t2 = _limpiar(t2).upper()
                if j == i:
                    partes.append("{\\c&H00D7FF&}" + t2 + "{\\r}")
                else:
                    partes.append(t2)
            ev.append(f"Dialogue: 2,{_t(ini)},{_t(fin_real)},Sub,,0,0,0,,{' '.join(partes)}")

    if fuente:
        ev.append(f"Dialogue: 1,{_t(max(0, dur - 3.5))},{_t(dur)},Fuente,,0,0,0,,{{\\fad(300,0)}}Fuente: {_limpiar(fuente)}")

    with open(ruta, "w", encoding="utf-8") as f:
        f.write(enc + "\n".join(ev) + "\n")


def _segmento(img, dur, salida, i):
    frames = max(1, int(round(dur * FPS)))
    if i % 2 == 0:
        z = f"1+0.14*on/{frames}"
    else:
        z = f"1.14-0.14*on/{frames}"
    vf = (
        f"scale={int(W*1.1)}:{int(H*1.1)}:force_original_aspect_ratio=increase,"
        f"crop={int(W*1.1)}:{int(H*1.1)},"
        f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
        "format=yuv420p"
    )
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", img, "-vf", vf,
          "-frames:v", str(frames), "-r", str(FPS), "-c:v", "libx264",
          "-preset", "veryfast", "-crf", "22", salida])


def render(audio, palabras, imagenes, titulo, fuente, salida, carpeta_tmp):
    os.makedirs(carpeta_tmp, exist_ok=True)
    dur = duracion(audio) + 0.4
    n = len(imagenes)
    por_img = dur / n
    segs = []
    for i, img in enumerate(imagenes):
        s = os.path.join(carpeta_tmp, f"seg{i}.mp4")
        _segmento(img, por_img, s, i)
        segs.append(s)

    lista = os.path.join(carpeta_tmp, "lista.txt")
    with open(lista, "w") as f:
        for s in segs:
            f.write(f"file '{os.path.abspath(s)}'\n")
    base = os.path.join(carpeta_tmp, "base.mp4")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
          "-i", lista, "-c", "copy", base])

    ass = os.path.join(carpeta_tmp, "subs.ass")
    crear_ass(palabras, titulo, fuente, dur, ass)

    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", base, "-i", audio,
          "-vf", f"ass={ass}", "-map", "0:v", "-map", "1:a",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
          "-c:a", "aac", "-b:a", "128k", "-shortest",
          "-movflags", "+faststart", salida])
    return salida
