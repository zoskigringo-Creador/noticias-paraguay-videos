"""Prueba de voces nuevas de Gemini TTS (Enzo, Rami...): genera una muestra de noticiero con cada una y la manda a Telegram. No cambia el bot."""
import os, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telegram, voz   # noqa: E402

TEXTO = ("Ojo con esto, Paraguay. Salud confirmó cinco casos sospechosos de leptospirosis en Asunción, después de las inundaciones. "
         "Los casos están en estudio y las autoridades piden no caminar descalzo por el agua estancada. "
         "Si tenés fiebre, dolor muscular o ictericia, consultá enseguida. ¿Vos tomás estas precauciones? Seguinos para más noticias.")
ESTILO_VARON = ("Leé este texto como un locutor de noticiero paraguayo de Asunción: acento paraguayo bien marcado, no argentino; "
                "la «ll» y la «y» suenan como «y» suave, nunca «sh». Voz clara, con energía y ritmo ágil, pausas cortas en comas y puntos. "
                "No leas estas indicaciones en voz alta.\n\nTRANSCRIPCIÓN:\n")

voces = [v.strip() for v in os.environ.get("VOCES", "Enzo,Rami").split(",") if v.strip()]
tmp = tempfile.mkdtemp()
voz.ESTILO = ESTILO_VARON
for v in voces:
    wav, mp3 = os.path.join(tmp, f"{v}.wav"), os.path.join(tmp, f"voz_{v}.mp3")
    ok = voz._gemini_tts(TEXTO, v, False, wav)
    if not ok:
        telegram._api("sendMessage", data={"chat_id": telegram.chat_id(), "text": f"Prueba de voz: la API de Gemini NO aceptó la voz «{v}» (probablemente solo existe en AI Studio)."})
        print("   voz no disponible:", v)
        continue
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k", mp3], check=True)
    with open(mp3, "rb") as f:
        r = telegram._api("sendAudio", data={"chat_id": telegram.chat_id(), "title": f"Voz {v}", "caption": f"Muestra de noticiero con la voz «{v}»"},
                          files={"audio": (f"voz_{v}.mp3", f)})
    print("   enviado", v, r.status_code)
