"""Prueba local del render con audio sintético (sin internet)."""
import os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from PIL import Image, ImageDraw
import render

tmp = "/tmp/prueba"; os.makedirs(tmp, exist_ok=True)
imgs = []
import imagenes
for i, c in enumerate([(30, 80, 160), (160, 60, 60), (40, 130, 80), (120, 70, 150)]):
    foto = Image.effect_noise((1600, 900), 60).convert("RGB"); d = ImageDraw.Draw(foto)
    for k in range(0, 1600, 160): d.rectangle([k, 0, k + 12, 900], fill=c)
    d.ellipse([500, 250, 1100, 650], fill=c, outline=(255, 255, 255), width=8)
    p = f"{tmp}/img{i}.jpg"; imagenes.componer_vertical(foto).save(p); imgs.append(p)
subprocess.run(["ffmpeg","-y","-loglevel","error","-f","lavfi","-i","sine=frequency=220:duration=12","-c:a","libmp3lame",f"{tmp}/a.mp3"],check=True)
texto = "Esto es una prueba del sistema de subtítulos animados para noticias de Paraguay, con palabras resaltadas una por una, hoy mismo.".split()
palabras = [(w, 0.5 + i*0.5, 0.5 + i*0.5 + 0.4) for i, w in enumerate(texto)]
render.render(f"{tmp}/a.mp3", palabras, imgs, "Corte de luz en Asunción: qué dice la ANDE", f"{tmp}/out.mp4", f"{tmp}/w")
print("ok", render.duracion(f"{tmp}/out.mp4"))
