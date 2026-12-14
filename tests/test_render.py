"""Prueba local del render con audio sintético (sin internet)."""
import os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from PIL import Image, ImageDraw
import render

tmp = "/tmp/prueba"; os.makedirs(tmp, exist_ok=True)
imgs = []
for i, c in enumerate([(30, 80, 160), (160, 60, 60), (40, 130, 80), (120, 70, 150)]):
    im = Image.new("RGB", (1080, 1920), c); d = ImageDraw.Draw(im)
    for k in range(0, 1920, 120): d.rectangle([0, k, 1080, k + 60], fill=tuple(min(255, x + 25) for x in c))
    p = f"{tmp}/img{i}.jpg"; im.save(p); imgs.append(p)
subprocess.run(["ffmpeg","-y","-loglevel","error","-f","lavfi","-i","sine=frequency=220:duration=12","-c:a","libmp3lame",f"{tmp}/a.mp3"],check=True)
texto = "Esto es una prueba del sistema de subtítulos animados para noticias de Paraguay, con palabras resaltadas una por una, hoy mismo.".split()
palabras = [(w, 0.5 + i*0.5, 0.5 + i*0.5 + 0.4) for i, w in enumerate(texto)]
render.render(f"{tmp}/a.mp3", palabras, imgs, "Corte de luz en Asunción: qué dice la ANDE", "ABC Color", f"{tmp}/out.mp4", f"{tmp}/w")
print("ok", render.duracion(f"{tmp}/out.mp4"))
