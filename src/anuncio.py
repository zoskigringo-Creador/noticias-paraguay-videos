"""Video publicitario a partir de una carpeta (anuncio.json + fotos ordenadas por nombre). Voz femenina, sin marca ni cierre de Ñandú."""
import glob, json, os, shutil, sys, tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "src"))
import render, telegram, voz     # noqa: E402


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
        render.render(os.path.join(tmp, "voz.mp3"), palabras, fotos, cfg["titulo"], out,
                      os.path.join(tmp, "w"), marca_agua=False)
        print(f"   anuncio listo: {out} ({render.duracion(out):.1f}s, {len(fotos)} fotos)")
        telegram.enviar_video(out, cfg["titulo"], cfg["descripcion"], cfg["hashtags"], cfg.get("instagram", ""), "", None,
                              cfg["descripcion"] + "\n" + " ".join(cfg["hashtags"]),
                              cfg["descripcion"] + "\n\n" + " ".join(cfg["hashtags"]) + "\n" + cfg.get("instagram", ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1])
