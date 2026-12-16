"""Configuración general. Aquí se ajusta casi todo sin tocar el resto del código."""
import os

NOMBRE_CANAL = os.getenv("NOMBRE_CANAL", "NOTICIAS PARAGUAY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

# Voz principal: Gemini TTS (misma clave gratuita). Voces: Kore, Aoede, Zephyr, Leda, Sulafat (femeninas);
# Puck, Fenrir, Charon, Orus, Achird (masculinas). Se puede cambiar con los secretos/variables VOZ_GEMINI.
VOZ_GEMINI_NORMAL = "Aoede"
VOZ_GEMINI_FUTBOL = "Fenrir"

# Respaldo: voces de Paraguay de Microsoft Edge (gratis)
VOZ_NORMAL = "es-PY-TaniaNeural"
VOZ_FUTBOL = "es-PY-MarioNeural"

SEGUNDOS_MAX = 59.0          # cada video dura como máximo esto
CANTIDAD_POR_TANDA = int(os.getenv("CANTIDAD", "5"))
MIN_FUTBOL_PROPORCION = 0.3  # al menos 30% de cada tanda es fútbol

FUENTES = [
    {
        "nombre": "ABC Color",
        "home": "https://www.abc.com.py/",
        "deportes": "https://www.abc.com.py/deportes/",
        "rss": ["https://www.abc.com.py/arc/outboundfeeds/rss/?outputType=xml"],
    },
    {
        "nombre": "Última Hora",
        "home": "https://www.ultimahora.com/",
        "deportes": "https://d10.ultimahora.com/",
        "rss": [],
    },
    {
        "nombre": "Telefuturo",
        "home": "https://www.telefuturo.com.py/",
        "deportes": None,
        "rss": [],
    },
    {
        "nombre": "La Nación",
        "home": "https://www.lanacion.com.py/",
        "deportes": None,
        "rss": ["https://www.lanacion.com.py/arc/outboundfeeds/rss/?outputType=xml"],
    },
]

TRENDS_RSS = "https://trends.google.com/trending/rss?geo=PY"

PALABRAS_FUTBOL = [
    "fútbol", "futbol", "olimpia", "cerro porteño", "libertad", "guaraní", "nacional",
    "albirroja", "selección", "gol", "conmebol", "libertadores", "sudamericana",
    "apertura", "clausura", "d10", "copa", "mundial", "eliminatorias", "tricolor",
]

# Fuentes de imágenes
PEXELS_URL = "https://api.pexels.com/v1/search"
