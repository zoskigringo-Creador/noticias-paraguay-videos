"""Prueba cómo lee Gemini las palabras guaraníes con saltillo (chaco'i, ñandu'i...) con distintas escrituras. Manda cada muestra a Telegram."""
import os, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telegram, voz   # noqa: E402

BASE = "Ojo con esto, Paraguay. El {w} se vendió a precio récord en la feria de Mariano Roque Alonso, y los productores están felices. ¿Vos ya lo probaste?"
VARIANTES = {"A_original": "chaco'i", "B_espacio": "chaco i", "C_coma": "chaco, i", "D_puntos": "chaco... i", "E_guion": "chaco-i"}
tmp = tempfile.mkdtemp()
for k, w in VARIANTES.items():
    wav, mp3 = os.path.join(tmp, k + ".wav"), os.path.join(tmp, f"chaco_{k}.mp3")
    if not voz._gemini_tts(BASE.format(w=w), "Aoede", False, wav):
        print("falló", k); continue
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k", mp3], check=True)
    with open(mp3, "rb") as f:
        telegram._api("sendAudio", data={"chat_id": telegram.chat_id(), "title": f"Prueba {k}", "caption": f"Opción {k}: «{w}»"}, files={"audio": (os.path.basename(mp3), f)})
    print("   enviado", k)
