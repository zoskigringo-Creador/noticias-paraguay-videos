"""Prueba del flujo completo con internet simulado (sin Gemini/TTS/Pexels reales)."""
import os, subprocess, sys
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ["GEMINI_API_KEY"] = "x"
import main, noticias, ia, voz, tempfile
main.HIST = os.path.join(tempfile.mkdtemp(), 'h.json')

NOTI = [{"titulo": f"Noticia de prueba número {i} sobre el apagón y el clima en Asunción", "url": f"https://x.py/n{i}-a-b-c",
         "fuente": ["ABC Color", "Última Hora"][i % 2], "futbol": i % 3 == 0} for i in range(12)]

def fake_gemini(prompt, json_mode=True, reintentos=5):
    if isinstance(prompt, str) and "elegidas" in prompt:
        return {"elegidas": [{"n": 0, "motivo": "clima"}, {"n": 3, "motivo": "ANDE"}, 1, 2, 4]}
    return {"titulo": "Apagón en Asunción: lo que tenés que saber",
            "guion": " ".join(["La ANDE informó que el servicio se normalizará pronto según ABC Color."] * 10),
            "imagenes": ["power outage city night"], "datos": [{"valor": "10.000", "etiqueta": "clientes sin energía", "dicho_como": "se normalizará pronto"}], "lugar": "Asunción", "portada": "10 mil clientes sin luz en Asunción", "entidades": ["ANDE Paraguay"], "hashtags": ["#Paraguay", "#ANDE"],
            "descripcion": "Resumen del día."}

def fake_tts(texto, voz_, futbol, wav):
    subprocess.run(["ffmpeg","-y","-loglevel","error","-f","lavfi","-i","sine=frequency=200:duration=62","-ar","24000","-ac","1",wav],check=True)
    return True

def fake_notaimgs(url, carpeta, maximo=8, inicio=0):
    from PIL import Image
    os.makedirs(carpeta, exist_ok=True); out=[]
    for i in range(3):
        p=os.path.join(carpeta, f"nota{i}.jpg")
        imagenes.componer_vertical(Image.new("RGB",(1600,900),(40*i+30,90,150))).save(p); out.append(p)
    return out

import imagenes
with mock.patch.object(noticias, "recolectar", lambda: [dict(n) for n in NOTI]), mock.patch.object(noticias, "solo_del_dia", lambda x: x), \
     mock.patch.object(noticias, "tendencias", lambda: ["apagón", "olimpia"]), \
     mock.patch.object(noticias, "leer_articulo", lambda u: "texto"), mock.patch.object(noticias, "google_noticias", lambda *a, **k: []), \
     mock.patch.object(ia, "_gemini", fake_gemini), mock.patch.object(ia, "curar_imagenes", lambda t, g, items: list(range(len(items)))), \
     mock.patch.object(voz, "_gemini_tts", fake_tts), \
     mock.patch.object(voz, "_modelos_tts", lambda k: ["m"]), \
     mock.patch.object(imagenes, "de_la_nota", fake_notaimgs), \
     mock.patch.object(imagenes, "stock", lambda *a, **k: []), \
     mock.patch.object(sys, "argv", ["main", "--tanda", "tarde", "--cantidad", "2", "--sin-telegram"]):
    main.main()
print(sorted(os.listdir(os.path.join(main.RAIZ, "salida"))))
