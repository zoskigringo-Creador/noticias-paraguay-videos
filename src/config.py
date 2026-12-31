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

SEGUNDOS_MAX = float(__import__("os").getenv("SEGUNDOS_MAX", "59"))          # cada video dura como máximo esto
CANTIDAD_POR_TANDA = int(os.getenv("CANTIDAD", "5"))
MIN_FUTBOL_PROPORCION = 0.2  # al menos 1 de cada tanda es fútbol (tope de 2 en el selector)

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

FUENTES += [
    {"nombre": "Diario HOY", "home": "https://www.hoy.com.py/", "deportes": "https://www.hoy.com.py/deportes", "rss": []},
    {"nombre": "La Tribuna", "home": "https://www.latribuna.com.py/", "deportes": None, "rss": []},
    {"nombre": "Megacadena", "home": "https://megacadena.com.py/", "deportes": None, "rss": []},
    {"nombre": "NPY", "home": "https://www.npy.com.py/", "deportes": None, "rss": []},
    {"nombre": "5Días", "home": "https://www.5dias.com.py/", "deportes": None, "rss": []},
    {"nombre": "InfoNegocios", "home": "https://infonegocios.com.py/", "deportes": None, "rss": []},
    {"nombre": "Extra", "home": "https://www.extra.com.py/", "deportes": None, "rss": []},
    {"nombre": "Crónica", "home": "https://www.cronica.com.py/", "deportes": None, "rss": []},
    {"nombre": "Popular", "home": "https://www.popular.com.py/", "deportes": None, "rss": []},
]

TRENDS_RSS = "https://trends.google.com/trending/rss?geo=PY"

PALABRAS_FUTBOL = [
    "fútbol", "futbol", "olimpia", "cerro porteño", "libertad", "guaraní", "nacional",
    "albirroja", "selección", "gol", "conmebol", "libertadores", "sudamericana",
    "apertura", "clausura", "d10", "copa", "mundial", "eliminatorias", "tricolor",
]

# Fuentes de imágenes
PEXELS_URL = "https://api.pexels.com/v1/search"

# PRUEBA hasta el domingo 3/1/2027: las noticias "livianas" (no fútbol) se leen con esta voz masculina. Para sacarla: dejar en "".
VOZ_PRUEBA_LIVIANOS = "Enzo"
