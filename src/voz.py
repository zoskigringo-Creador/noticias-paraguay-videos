"""Voz en español de Paraguay (edge-tts, gratis) con tiempos palabra por palabra."""
import asyncio
import re

import edge_tts

from config import SEGUNDOS_MAX
from render import duracion


async def _sintetizar(texto, voz, rate, mp3):
    com = edge_tts.Communicate(texto, voz, rate=rate, boundary="WordBoundary")
    palabras = []
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                ini = ch["offset"] / 1e7
                palabras.append((ch["text"], ini, ini + ch["duration"] / 1e7))
    return palabras


def _estimar(texto, dur):
    ws = texto.split()
    total = sum(len(w) + 2 for w in ws)
    t, out = 0.2, []
    util = max(0.5, dur - 0.5)
    for w in ws:
        d = util * (len(w) + 2) / total
        out.append((w, t, t + d))
        t += d
    return out


def sintetizar(texto, voz, mp3):
    """Devuelve lista de (palabra, inicio, fin). Acelera un poco si pasa del límite."""
    for rate in ["+0%", "+8%", "+15%", "+22%"]:
        palabras = asyncio.run(_sintetizar(texto, voz, rate, mp3))
        dur = duracion(mp3)
        if dur <= SEGUNDOS_MAX:
            break
        print(f"   audio {dur:.1f}s > {SEGUNDOS_MAX}s, acelero ({rate})")
    if len(palabras) < len(texto.split()) * 0.6:
        print("   ! sin tiempos por palabra, los estimo")
        palabras = _estimar(texto, dur)
    return palabras, dur
