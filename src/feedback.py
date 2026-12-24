"""Videos que marcaste como malos: respondés al video en Telegram con 'malo' (y el motivo) y el bot rehace esa misma nota."""

import bandeja


def leer_malos():
    """Anota lo nuevo de Telegram y devuelve los 'malo' pendientes (los marca como hechos). Las aprobaciones quedan anotadas para el publicador."""
    bandeja.recibir()
    est = bandeja._json(bandeja.FEEDBACK, {"offset": 0, "malos": []})
    pendientes = [m for m in est["malos"] if not m.get("hecho", True)]
    for m in pendientes:
        m["hecho"] = True
    bandeja._guardar(bandeja.FEEDBACK, est)
    return pendientes
