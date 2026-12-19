"""Anuncio de Rodrigo Cáceres: voz burlona (Gemini) + subtítulos discretos sobre el video base, y envío a Telegram."""
import os, subprocess, sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "src"))
import render, telegram, voz     # noqa: E402

BASE = os.path.join(RAIZ, "anuncios", "rodrigo_caceres", "base.mp4")
SALIDA = os.path.join(RAIZ, "salida", "Rodrigo_Caceres_anuncio.mp4")

GUION = ("¿Cansado del mismo corte de mierda? Sí, ya sé, ya sé... se te nota de lejos. "
         "Entonces es momento de que vengas a la barbería de Rodrigo Cáceres. "
         "Fades prolijos, barba afilada, y salís con otra cara. "
         "Buscalo en TikTok: roy uno tres nueve cuatro. "
         "Y dale, que el espejo te lo va a agradecer.")

voz.ESTILO = ("Leé este texto como un locutor de publicidad paraguayo, hombre adulto, de voz grave, ronca y bien masculina, burlón y canchero: tono de cargada amistosa "
              "entre amigos, con picardía en la pregunta inicial y una pausa corta después de ella, energía alta, ritmo ágil, "
              "y un cierre entusiasta y convincente. Nada monótono ni robótico. Texto:\n\n")


def ass(palabras, ruta):
    def t(s):
        h, m, s = int(s // 3600), int(s % 3600 // 60), s % 60
        return f"{h}:{m:02d}:{s:05.2f}"
    cab = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\n"
           "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,"
           "ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
           "Style: S,Poppins,54,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,120,120,215,1\n\n"
           "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    ev = []
    for i in range(0, len(palabras), 3):
        g = palabras[i:i + 3]
        fin = g[-1][2] + 0.25
        if i + 3 < len(palabras):
            fin = min(fin, palabras[i + 3][1])
        ev.append(f"Dialogue: 0,{t(g[0][1])},{t(fin)},S,,0,0,0,,{' '.join(x[0] for x in g)}")
    open(ruta, "w", encoding="utf-8").write(cab + "\n".join(ev) + "\n")


def main():
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    mp3, sub = os.path.join(RAIZ, "salida", "voz.mp3"), os.path.join(RAIZ, "salida", "subs.ass")
    palabras, dur = voz.sintetizar(GUION, False, mp3)
    ass(palabras, sub)
    vdur = render.duracion(BASE)
    extra = max(0.0, dur + 1.0 - vdur)         # si la voz es más larga que el video, se congela el último cuadro (tarjeta final)
    fuentes = os.path.join(RAIZ, "assets", "fonts")
    vf = f"tpad=stop_mode=clone:stop_duration={extra:.2f}," if extra else ""
    vf += f"subtitles={sub}:fontsdir={fuentes}"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", BASE, "-i", mp3, "-vf", vf,
                    "-af", "apad", "-map", "0:v", "-map", "1:a", "-t", f"{vdur + extra:.2f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", SALIDA], check=True)
    print(f"listo: {SALIDA} ({render.duracion(SALIDA):.1f}s, voz {dur:.1f}s)")
    desc = "¿Cansado del mismo corte? Pasá por la barbería de Rodrigo Cáceres. TikTok: @roy1394"
    tags = ["#barberia", "#barbero", "#fade", "#corte", "#paraguay", "#rodrigocaceres"]
    telegram.enviar_video(SALIDA, "Anuncio Rodrigo Cáceres (barbero) - TikTok @roy1394", desc, tags,
                          "Anuncio propio, no es una noticia", "", None,
                          desc + "\n" + " ".join(tags), desc + "\n\n" + " ".join(tags))


if __name__ == "__main__":
    main()
