"""Genera una tanda de videos de noticias de Paraguay y los manda a Telegram."""
import argparse
import json
import os
import shutil
import sys
import traceback
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))

import config
import portada
import tarjetas
import ia
import imagenes
import noticias
import render
import telegram
import voz

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HIST = os.path.join(RAIZ, "data", "publicadas.json")


def cargar_hist():
    try:
        return json.load(open(HIST))
    except Exception:
        return []


def guardar_hist(h):
    json.dump(h[-400:], open(HIST, "w"), indent=0, ensure_ascii=False)


def tanda_actual():
    h = datetime.now(timezone.utc).hour  # Paraguay = UTC-3
    return "manana" if h < 14 else ("tarde" if h < 21 else "noche")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tanda", default=None, choices=["manana", "tarde", "noche"])
    ap.add_argument("--cantidad", type=int, default=config.CANTIDAD_POR_TANDA)
    ap.add_argument("--sin-telegram", action="store_true")
    a = ap.parse_args()
    tanda = a.tanda or tanda_actual()
    print(f"=== Tanda: {tanda} | videos: {a.cantidad} ===")

    if not a.sin_telegram:
        telegram.verificar()
        telegram.chat_id()

    hist = cargar_hist()
    todas = [n for n in noticias.solo_del_dia(noticias.recolectar()) if n["url"] not in hist]
    if len(todas) < 3:
        msg = "No pude leer suficientes noticias (revisa los logs de GitHub Actions)."
        print(msg)
        if not a.sin_telegram:
            telegram.enviar_texto("⚠️ " + msg)
        sys.exit(1)

    tend = noticias.tendencias()
    print("Tendencias:", tend[:8])
    try:
        leidas = noticias.mas_leidas()
        print(f"Lo más leído detectado: {len(leidas)} notas")
    except Exception as e:
        leidas = []
        print("   ! no pude leer 'lo más leído':", e)
    elegidas = ia.elegir(todas, tend, a.cantidad, leidas)
    print("Elegidas:")
    for n in elegidas:
        print(f"  - {'[F] ' if n['futbol'] else ''}{n['fuente']}: {n['titulo']}  -> {n.get('motivo', '')}")

    salida = os.path.join(RAIZ, "salida")
    shutil.rmtree(salida, ignore_errors=True)
    os.makedirs(salida)
    ok = 0
    for i, n in enumerate(elegidas, 1):
        print(f"\n--- Video {i}/{len(elegidas)}: {n['titulo']}")
        tmp = os.path.join(RAIZ, "tmp", f"v{i}")
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        try:
            ctx = noticias.leer_articulo(n["url"])
            g = ia.guion(n, ctx, tanda, n["futbol"])
            palabras, dur = voz.sintetizar(g["guion"], n["futbol"], os.path.join(tmp, "voz.mp3"))
            fotos, resumen_fotos = imagenes.buscar(n["url"], g, os.path.join(tmp, "img"), 9, ia,
                                                   noticias.relacionadas(n, todas))
            n["motivo"] = (n.get("motivo", "") + f" | fotos: {resumen_fotos}").strip(" |")
            out = os.path.join(salida, f"{tanda}_{i:02d}.mp4")
            try:
                tar = tarjetas.construir(g, palabras, os.path.join(tmp, "tar"), dur)
            except Exception as e:
                tar = []
                print("   ! tarjetas de dato:", e)
            try:
                m = tarjetas.construir_mapa(g, palabras, os.path.join(tmp, "tar"), dur, tar)
                if m:
                    tar.append(m)
            except Exception as e:
                print("   ! mapa:", e)
            print(f"   tarjetas sincronizadas (datos y mapa): {len(tar)}")
            outro = os.path.join(RAIZ, "assets", "outro.mp4")
            render.render(os.path.join(tmp, "voz.mp3"), palabras, fotos, g["titulo"], out,
                          os.path.join(tmp, "w"), tarjetas=tar, outro=outro)
            foto_portada = next((f for f in fotos if not os.path.basename(f).startswith("tarjeta")), None)
            ruta_portada = None
            if foto_portada:
                try:
                    ruta_portada = portada.crear(foto_portada, g.get("portada") or g["titulo"],
                                                 os.path.join(salida, f"{tanda}_{i:02d}_portada.jpg"))
                except Exception as e:
                    print("   ! portada:", e)
            print(f"   video listo: {out} ({render.duracion(out):.1f}s)")
            json.dump(g, open(os.path.join(salida, f"{tanda}_{i:02d}.json"), "w"), ensure_ascii=False, indent=1)
            if not a.sin_telegram:
                telegram.enviar_video(out, g["titulo"], g.get("descripcion", ""), g.get("hashtags", []), n["url"], n.get("motivo", ""), ruta_portada)
            hist.append(n["url"])
            ok += 1
        except Exception:
            print("   ! ERROR en este video, sigo con el siguiente:")
            traceback.print_exc()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        guardar_hist(hist)

    print(f"\nListo: {ok}/{len(elegidas)} videos")
    if not a.sin_telegram:
        try:
            telegram.enviar_texto(f"Tanda de {tanda}: {ok} de {len(elegidas)} videos listos.")
        except Exception as e:
            print("   ! no pude enviar el resumen:", e)
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
