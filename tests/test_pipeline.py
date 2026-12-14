"""Prueba del flujo completo con internet simulado (sin Gemini/TTS/Pexels reales)."""
import os, subprocess, sys
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ["GEMINI_API_KEY"] = "x"
import main, noticias, ia, voz

NOTI = [{"titulo": f"Noticia de prueba número {i} sobre el apagón y el clima en Asunción", "url": f"https://x.py/n{i}-a-b-c",
         "fuente": ["ABC Color", "Última Hora"][i % 2], "futbol": i % 3 == 0} for i in range(12)]

def fake_gemini(prompt, json_mode=True, reintentos=5):
    if "elegidas" in prompt:
        return {"elegidas": [0, 3, 1, 2, 4]}
    return {"titulo": "Apagón en Asunción: lo que tenés que saber",
            "guion": " ".join(["La ANDE informó que el servicio se normalizará pronto según ABC Color."] * 10),
            "imagenes": ["power outage city night"], "hashtags": ["#Paraguay", "#ANDE"],
            "descripcion": "Resumen del día."}

async def fake_sint(texto, voz_, rate, mp3):
    subprocess.run(["ffmpeg","-y","-loglevel","error","-f","lavfi","-i","sine=frequency=200:duration=40","-c:a","libmp3lame",mp3],check=True)
    ws = texto.split(); return [(w, i*0.5, i*0.5+0.4) for i, w in enumerate(ws)]

with mock.patch.object(noticias, "recolectar", lambda: [dict(n) for n in NOTI]), \
     mock.patch.object(noticias, "tendencias", lambda: ["apagón", "olimpia"]), \
     mock.patch.object(noticias, "leer_articulo", lambda u: "texto"), \
     mock.patch.object(ia, "_gemini", fake_gemini), \
     mock.patch.object(voz, "_sintetizar", fake_sint), \
     mock.patch.object(sys, "argv", ["main", "--tanda", "tarde", "--cantidad", "2", "--sin-telegram"]):
    main.main()
print(sorted(os.listdir(os.path.join(main.RAIZ, "salida"))))
