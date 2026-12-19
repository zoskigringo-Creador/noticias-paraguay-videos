"""Video de noticia armado con material aportado por el editor (clips de video sin marca de agua) en vez de buscar fotos.
Uso: python src/aporte.py anuncios/<carpeta>   (con aporte.json + los mp4). El guion lo escribe el mismo guionista del canal."""
import json, os, shutil, sys, tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "src"))
import clips, ia, portada, render, telegram, voz     # noqa: E402


def main(carpeta):
    cfg = json.load(open(os.path.join(carpeta, "aporte.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp()
    try:
        noticia = {"titulo": cfg["titulo"], "url": "", "fuente": "aporte", "futbol": False, "n_fotos": 9}
        if cfg.get("correccion"):
            noticia["correccion"] = cfg["correccion"]
        g = ia.guion(noticia, cfg["contexto"], "manana", False)
        print("GUION:", g["guion"])
        palabras, dur = voz.sintetizar(g["guion"], False, os.path.join(tmp, "voz.mp3"))
        if dur < 14:
            raise RuntimeError(f"audio demasiado corto ({dur:.1f}s)")
        # reparto del tiempo: cada clip dura según su peso, y entre todos cubren la voz (hay 0,4 s de transición entre clips)
        n = len(cfg["clips"])
        total = dur + 0.4 + 0.4 * (n - 1) + 1.0
        pesos = sum(c["peso"] for c in cfg["clips"])
        listos = []
        for i, c in enumerate(cfg["clips"]):
            src = os.path.join(carpeta, c["archivo"])
            w, h, d = clips._info(src)
            ini = min(float(c.get("inicio", 0)), max(0.0, d - 2.5))
            dd = min(total * c["peso"] / pesos, d - ini - 0.05)
            sal = os.path.join(tmp, f"clip{i}.mp4")
            clips._vertical(src, ini, dd, sal, w, h)
            listos.append(sal)
            print(f"   clip {c['archivo']}: {dd:.1f}s desde {ini:.1f}s")
        os.makedirs(os.path.join(RAIZ, "salida"), exist_ok=True)
        out = os.path.join(RAIZ, "salida", "aporte_" + os.path.basename(carpeta.rstrip("/")) + ".mp4")
        outro = os.path.join(RAIZ, "assets", "outro.mp4")
        render.render(os.path.join(tmp, "voz.mp3"), palabras, listos, g["titulo"], out, os.path.join(tmp, "w"), outro=outro)
        print(f"   video listo: {out} ({render.duracion(out):.1f}s)")
        por = None
        try:
            fr = os.path.join(tmp, "frame.jpg")
            import subprocess
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1.0", "-i", listos[0], "-frames:v", "1", fr], check=True)
            por = portada.crear(fr, g.get("portada") or g["titulo"], os.path.join(RAIZ, "salida", "aporte_portada.jpg"))
        except Exception as e:
            print("   ! portada:", e)
        desc = (g.get("descripcion", "") + "\n" + cfg.get("creditos", "")).strip()
        telegram.enviar_video(out, g["titulo"], desc, g.get("hashtags", []), "", "", por,
                              g.get("texto_tiktok", "") + "\n" + cfg.get("creditos", ""),
                              g.get("texto_instagram", "") + "\n" + cfg.get("creditos", ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1])
