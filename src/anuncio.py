"""Video publicitario a partir de una carpeta (anuncio.json + fotos ordenadas por nombre). Voz femenina, sin marca ni cierre de Ñandú."""
import glob, json, os, shutil, sys, tempfile

import cv2
import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "src"))
import render, telegram, voz     # noqa: E402


W, H = 1080, 1920


def preparar(ruta, destino):
    """Foto completa (sin estirar ni recortar) centrada sobre su propio fondo desenfocado y oscurecido, 1080x1920."""
    src = cv2.imread(ruta, cv2.IMREAD_COLOR)
    h, w = src.shape[:2]
    k = max(W / w, H / h)
    fondo = cv2.resize(src, (int(w * k) + 1, int(h * k) + 1), interpolation=cv2.INTER_AREA)
    y0, x0 = (fondo.shape[0] - H) // 2, (fondo.shape[1] - W) // 2
    fondo = cv2.GaussianBlur(fondo[y0:y0 + H, x0:x0 + W], (0, 0), 38)
    fondo = (fondo * 0.55).astype(np.uint8)
    e = min(W / w, H * 0.80 / h)                       # entra entera: a lo ancho o hasta el 80 % del alto
    fw, fh = int(round(w * e)), int(round(h * e))
    fg = cv2.resize(src, (fw, fh), interpolation=cv2.INTER_LANCZOS4)
    x, y = (W - fw) // 2, (H - fh) // 2 - 40
    fondo[max(0, y):max(0, y) + fh, x:x + fw] = fg[:H - max(0, y), :]
    cv2.imwrite(destino, fondo, [cv2.IMWRITE_JPEG_QUALITY, 96])
    json.dump({"zmax": 1.08, "obj": []}, open(os.path.splitext(destino)[0] + ".cam.json", "w"))


def main(carpeta):
    cfg = json.load(open(os.path.join(carpeta, "anuncio.json"), encoding="utf-8"))
    fotos = sorted(glob.glob(os.path.join(carpeta, "*.jpg")))
    tmp = tempfile.mkdtemp()
    try:
        palabras, dur = voz.sintetizar(cfg["guion"], False, os.path.join(tmp, "voz.mp3"))
        if dur < 14:
            raise RuntimeError(f"audio demasiado corto ({dur:.1f}s)")
        os.makedirs(os.path.join(RAIZ, "salida"), exist_ok=True)
        out = os.path.join(RAIZ, "salida", os.path.basename(carpeta.rstrip("/")) + ".mp4")
        listas = []
        noticia = cfg.get("estilo") == "noticia"
        if noticia:                                   # videos propios: se cortan a lo que dura la voz, sin su audio
            import clips
            for i, f in enumerate(sorted(glob.glob(os.path.join(carpeta, "*.mp4")))):
                w, h, d = clips._info(f)
                dst = os.path.join(tmp, f"clip{i}.mp4")
                clips._vertical(f, 0.0, min(d - 0.1, dur + 0.4), dst, w, h)
                listas.append(dst)
        for i, f in enumerate(fotos):
            d = os.path.join(tmp, f"foto{i}.jpg")
            preparar(f, d)
            listas.append(d)
        render.render(os.path.join(tmp, "voz.mp3"), palabras, listas, cfg["titulo"], out,
                      os.path.join(tmp, "w"), marca_agua=noticia,
                      outro=(os.path.join(RAIZ, "assets", "outro.mp4") if noticia else None))
        print(f"   anuncio listo: {out} ({render.duracion(out):.1f}s, {len(fotos)} fotos)")
        ruta_portada = None
        if noticia and listas:                         # portada: un cuadro del video propio con el título encima
            import subprocess, portada
            cuadro = os.path.join(tmp, "cuadro.jpg")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(cfg.get("portada_t", 3)), "-i", listas[0],
                            "-frames:v", "1", "-q:v", "2", cuadro], check=True)
            ruta_portada = portada.crear(cuadro, cfg["titulo"], os.path.join(RAIZ, "salida", "portada.jpg"))
        telegram.enviar_video(out, cfg["titulo"], cfg["descripcion"], cfg["hashtags"], cfg.get("instagram", ""), "", ruta_portada,
                              cfg["descripcion"] + "\n" + " ".join(cfg["hashtags"]),
                              cfg["descripcion"] + "\n\n" + " ".join(cfg["hashtags"]) + "\n" + cfg.get("instagram", ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1])
