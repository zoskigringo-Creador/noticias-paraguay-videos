"""Genera una tanda de videos de noticias de Paraguay y los manda a Telegram."""
import argparse
from zoneinfo import ZoneInfo
import json
import os
import re
import shutil
import sys
import traceback
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))

import clips
import redes
import config
import portada
import tarjetas
import ia
import imagenes
import noticias
import render
import feedback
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


DESCARTADAS = os.path.join(RAIZ, "data", "descartadas.json")
HORAS_DESCARTE = 20


def descartadas_recientes():
    """URLs que en las últimas horas se descartaron por falta de material: no se vuelven a probar en cada tanda."""
    try:
        d = json.load(open(DESCARTADAS))
    except Exception:
        return set()
    lim = datetime.now(timezone.utc).timestamp() - HORAS_DESCARTE * 3600
    return {u for u, v in d.items() if v.get("t", 0) >= lim}


def anotar_descartada(url, motivo):
    try:
        d = json.load(open(DESCARTADAS))
    except Exception:
        d = {}
    lim = datetime.now(timezone.utc).timestamp() - 72 * 3600
    d = {u: v for u, v in d.items() if v.get("t", 0) >= lim}
    d[url] = {"t": datetime.now(timezone.utc).timestamp(), "motivo": motivo}
    json.dump(d, open(DESCARTADAS, "w"), ensure_ascii=False, indent=0)


def _sin_descartadas(lista):
    desc = descartadas_recientes()
    res = [n for n in lista if n["url"] not in desc]
    if len(lista) - len(res):
        print(f"descartadas hace poco por falta de material (no las pruebo de nuevo): {len(lista) - len(res)}")
    return res if len(res) >= 6 else lista


def guion_de_corrida(ref, vieja, nueva, g_nuevo):
    """ref = 'run:ID:manana_01'. Baja el guion (y títulos/textos) de ese video desde el archivo de esa corrida y cambia
    `vieja` por `nueva` en todos los textos. Si no se puede, sigue con el guion nuevo."""
    import glob
    import subprocess
    try:
        _, rid, nombre = ref.split(":")
        carpeta = os.path.join(RAIZ, "tmp", "corrida_" + rid)
        subprocess.run(["gh", "run", "download", rid, "-n", "videos", "-D", carpeta], check=True, capture_output=True, timeout=300)
        ruta = next(iter(glob.glob(os.path.join(carpeta, "**", nombre + ".json"), recursive=True)), None)
        g = json.load(open(ruta, encoding="utf-8"))
        pat = re.compile("|".join(re.escape(x) for x in ("doce mil millones", "12 mil millones", "12.000 millones", vieja, "12 millones") if x), re.I)
        def fix(v):
            if isinstance(v, str):
                return pat.sub(nueva, v)
            if isinstance(v, list):
                return [fix(x) for x in v]
            if isinstance(v, dict):
                return {k: fix(x) for k, x in v.items()}
            return v
        g = fix(g)
        print(f"   guion del video original recuperado ({len(g['guion'].split())} palabras): {g['guion']}")
        return g
    except Exception as e:
        print("   ! no pude recuperar el guion original:", type(e).__name__, str(e)[:200])
        raise


def relacionadas_de(n, todas, ia_tambien=True):
    """Mismo hecho en otros diarios: coincidencia de títulos + Gemini sobre las notas de hoy + Google Noticias."""
    urls = list(noticias.relacionadas(n, todas))
    usar_ia = ia_tambien
    for fn, nombre in ((lambda: ia.misma_noticia(n, todas) if usar_ia else [], "Gemini"),
                       (lambda: noticias.google_noticias(n["titulo"], n["url"]), "Google Noticias")):
        try:
            for u in fn():
                if u not in urls and u != n["url"]:
                    urls.append(u)
        except Exception as e:
            print(f"   ! relacionadas ({nombre}):", e)
    if not urls:                                    # una segunda búsqueda con las primeras palabras del título (suele traer más notas del mismo hecho)
        try:
            corto = " ".join(n["titulo"].split()[:7])
            urls += [u for u in noticias.google_noticias(corto, n["url"], maximo=5) if u not in urls and u != n["url"]]
        except Exception as e:
            print("   ! relacionadas (Google, título corto):", e)
    print(f"   notas del mismo hecho en otros diarios: {len(urls)}")
    return urls[:7]


def elegir_con_fotos(candidatas, todas, cantidad):
    """Entre las candidatas del radar, prioriza las que tienen material (fotos reales) y mantiene la cuota de fútbol."""
    from concurrent.futures import ThreadPoolExecutor
    base = os.path.join(RAIZ, "tmp", "conteo")
    shutil.rmtree(base, ignore_errors=True)

    def medir(k_n):
        k, n = k_n
        n["_rel"] = relacionadas_de(n, todas, ia_tambien=False)     # sin gastar cuota de Gemini en las 9 candidatas
        propias = imagenes.contar_fotos(n["url"], os.path.join(base, f"{k}"))
        otras = sum(min(2, imagenes.contar_fotos(u, os.path.join(base, f"{k}_{j}"))) for j, u in enumerate(n["_rel"][:3]))
        n["n_fotos"] = propias + otras
        return n

    with ThreadPoolExecutor(max_workers=3) as ex:
        medidas = list(ex.map(medir, enumerate(candidatas)))
    shutil.rmtree(base, ignore_errors=True)
    for n in medidas:
        print(f"  fotos disponibles ({n['n_fotos']}): {n['titulo'][:70]}")
    orden = sorted(range(len(medidas)), key=lambda i: (medidas[i]["n_fotos"] < 4, medidas[i]["n_fotos"] < 3, medidas[i]["n_fotos"] < 2, i))    # con material primero, respetando el radar
    elegidas = [medidas[i] for i in orden[:cantidad]]
    min_fut = max(1, round(cantidad * config.MIN_FUTBOL_PROPORCION))
    if sum(1 for n in elegidas if n["futbol"]) < min_fut:                               # no perder la cuota de fútbol
        resto = [medidas[i] for i in orden[cantidad:] if medidas[i]["futbol"]]
        for n in resto[:min_fut]:
            cand = [x for x in elegidas if not x["futbol"]]
            if cand:
                elegidas[elegidas.index(cand[-1])] = n
    reserva = sorted([m for m in medidas if m not in elegidas], key=lambda m: -m["n_fotos"])
    return elegidas, reserva


TANDAS = os.path.join(RAIZ, "data", "tandas.json")


def marcar_tanda(tanda):
    """Anota que esta tanda ya salió hoy: los disparos de respaldo del cron la saltean."""
    hoy = datetime.now(ZoneInfo("America/Asuncion")).strftime("%Y-%m-%d")
    try:
        d = json.load(open(TANDAS))
    except Exception:
        d = {}
    d = {k: v for k, v in d.items() if k >= hoy}
    d.setdefault(hoy, [])
    if tanda not in d[hoy]:
        d[hoy].append(tanda)
    json.dump(d, open(TANDAS, "w"))


EVITAR = os.path.join(RAIZ, "data", "evitar.json")


def evitar_temas(noticias):
    """Saca de la elección los temas que el editor pidió pausar (data/evitar.json: {"hasta": "AAAA-MM-DD", "palabras": [...]})."""
    try:
        d = json.load(open(EVITAR))
    except Exception:
        return noticias
    hoy = datetime.now(ZoneInfo("America/Asuncion")).strftime("%Y-%m-%d")
    if hoy > d.get("hasta", "0000-00-00"):
        return noticias
    pal = [p.lower() for p in d.get("palabras", [])]
    ok = [n for n in noticias if not any(p in n["titulo"].lower() for p in pal)]
    if len(ok) >= 5:
        print(f"Temas en pausa hasta {d['hasta']}: quito {len(noticias) - len(ok)} noticias ({', '.join(pal[:4])}...)")
        return ok
    return noticias


TITULOS = os.path.join(RAIZ, "data", "titulos.json")


def anotar_titulo(titulo):
    try:
        t = json.load(open(TITULOS))
    except Exception:
        t = []
    t.append(titulo)
    json.dump(t[-80:], open(TITULOS, "w"), ensure_ascii=False)


def previas_de(hist, n=60):
    """Lo ya enviado, como texto: la parte legible de cada URL (el título casi siempre va en ella)."""
    try:
        out = list(json.load(open(TITULOS)))
    except Exception:
        out = []
    for u in hist[-n:]:
        slug = [x for x in u.rstrip("/").split("/") if x][-1] if u else ""
        slug = slug.rsplit(".", 1)[0].replace("-", " ").replace("_", " ")
        if len(slug.split()) >= 3:
            out.append(slug)
    return out


def tanda_actual():
    h = datetime.now(ZoneInfo("America/Asuncion")).hour
    return "manana" if h < 10 else ("mediodia" if h < 15 else ("tarde" if h < 19 else "noche"))


def _avisar_voz(titulo, a):
    """Cuenta en Telegram lo que el sistema corrigió solo en el audio de este video."""
    avisos, voz.EVENTOS[:] = list(voz.EVENTOS), []
    if a.sin_telegram or not avisos:
        return
    try:
        telegram.enviar_texto(f"Aviso sobre el video «{titulo[:90]}»: " + " ".join(avisos))
    except Exception as e:
        print("   ! no pude enviar el aviso de voz:", e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tanda", default=None, choices=["manana", "mediodia", "tarde", "noche"])
    ap.add_argument("--cantidad", type=int, default=config.CANTIDAD_POR_TANDA)
    ap.add_argument("--sin-telegram", action="store_true")
    ap.add_argument("--correccion", default="", help="indicación del editor para el guion de la noticia rehecha (con --solo)")
    ap.add_argument("--aportes", default="", help="videos propios del editor (carpeta aportes/, separados por coma) que abren el video; con --solo")
    ap.add_argument("--voz-base", default="", help="audio de un video aprobado (carpeta aportes/): se conserva su voz y solo se cambia una frase (con --solo)")
    ap.add_argument("--frase-vieja", default="", help="con --voz-base: lo que dice mal el audio (ej: doce millones)")
    ap.add_argument("--frase-nueva", default="", help="con --voz-base: lo que debe decir (ej: mil doscientos millones)")
    ap.add_argument("--solo", default="", help="rehacer solo la noticia cuyo título contenga este texto (ignora el historial)")
    a = ap.parse_args()
    tanda = a.tanda or tanda_actual()
    cantidad_base = a.cantidad          # sin reemplazos ni rehacer: si es 0, esta corrida no cuenta como la tanda del día
    print(f"=== Tanda: {tanda} | videos: {a.cantidad} ===")

    if not a.sin_telegram:
        telegram.verificar()
        telegram.chat_id()

    rehacer = []
    if not a.sin_telegram and not a.solo:
        try:
            malos = feedback.leer_malos()
            vistas = set()
            for m in malos:
                if m.get("url") and m["url"] not in vistas:
                    vistas.add(m["url"])
                    rehacer.append(m)
            sin_url = [m for m in malos if not m.get("url")]
            if malos:
                extra = min(len(sin_url), 4)
                a.cantidad += extra
                partes = []
                if rehacer:
                    partes.append(f"rehago {len(rehacer)} video(s) de la misma noticia con tu comentario")
                if extra:
                    partes.append(f"hago {extra} de reemplazo con otra noticia (no pude saber de qué nota era)")
                telegram.enviar_texto(f"Anoté {len(malos)} video(s) que marcaste como malos: " + " y ".join(partes) + ".")
        except Exception as e:
            print("   ! no pude leer tus avisos de Telegram:", e)

    hist = cargar_hist()
    recolectadas = noticias.recolectar()
    todas = [n for n in noticias.solo_del_dia(recolectadas) if n["url"] not in hist or a.solo]
    if a.solo:
        import unicodedata
        def _plano(t):
            return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")
        pals = _plano(a.solo).split()
        buscadas = [n for n in recolectadas if all(p in _plano(n["titulo"]) for p in pals)]   # sin tildes y aunque ya no sea "del día"
        todas += [b for b in buscadas if b not in todas]       # el resto de las noticias de hoy sigue sirviendo para buscar el mismo hecho en otros diarios
    EXTRAS = []
    if a.solo and a.solo.startswith("http"):
        partes = [x for x in re.split(r"[\s,]+", a.solo.strip()) if x.startswith("http")]
        if len(partes) > 1:
            a.solo, EXTRAS = partes[0], partes[1:]
            print(f"   varias notas del mismo hecho: la principal + {len(EXTRAS)} más")
    for _tag, _env in ((r"\[MUSICA=(\w+)\]", "MUSICA"), (r"\[MINFOTOS=(\d+)\]", "MINFOTOS"), (r"\[FOTOS=(tema)\]", "FOTOS_TEMA"), (r"\[TEMAS=([^\]]+)\]", "TEMAS")):
        _m = re.search(_tag, a.correccion or "")
        if _m:
            os.environ[_env] = _m.group(1)
            a.correccion = re.sub(_tag + r"\s*", "", a.correccion)
    # opciones dentro de la corrección: [LARGO=60] duración objetivo en segundos, [VOZ=MUJER] voz Aoede aunque sea fútbol
    m_largo = re.search(r"\[LARGO=(\d+)\]", a.correccion or "")
    if m_largo:
        os.environ["LARGO_SEG"] = m_largo.group(1)
        voz.SEGUNDOS_MAX = config.SEGUNDOS_MAX = float(int(m_largo.group(1)) + 12)       # el tope de 59 s no vale para este video
    if re.search(r"\[VOZ=MUJER\]", a.correccion or ""):
        os.environ["VOZ_MUJER"] = "1"
    a.correccion = re.sub(r"\[(LARGO=\d+|VOZ=MUJER)\]\s*", "", a.correccion or "")
    if a.solo and not buscadas:
        # ya no está en las portadas: se busca en Google Noticias (o se usa el enlace si pegaste uno)
        urls = [a.solo] if a.solo.startswith("http") else noticias.google_noticias(a.solo, "", maximo=3)
        for u in urls:
            html = noticias._get(u) or ""
            m = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', html) or re.search(r"<title>([^<]+)", html)
            if m:
                tit = re.sub(r"\s+", " ", m.group(1)).strip()
                tit = re.sub(r"^[^/|]{2,25}\s[/|]\s+", "", tit)       # "La Nación / título" -> "título" (el prefijo arruina la búsqueda en otros diarios)
                tit = re.sub(r"\s+[|–-]\s+[^|–-]{2,30}$", "", tit)
                buscadas = [{"titulo": tit, "url": u, "fuente": u.split("/")[2].replace("www.", ""), "futbol": noticias.es_futbol(tit, u)}]
                print(f"   encontrada en Google Noticias: {tit} ({u})")
                break
        todas += [b for b in buscadas if b not in todas]
    if a.solo:
        print(f"--solo '{a.solo}': {len(buscadas)} noticia(s) encontradas")
        for b in buscadas[:1]:
            try:
                noticias.diagnostico_nota(b["url"])
            except Exception as e:
                print("   ! diagnóstico:", e)
        if not buscadas:
            telegram.enviar_texto(f"No encontré hoy una noticia con '{a.solo}' en el título.")
            sys.exit(1)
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
    if a.solo and a.correccion:
        buscadas[0]["correccion"] = a.correccion
    forzadas = []
    for m in rehacer:                                   # "malo" sobre un video: se rehace esa misma nota, con tu comentario como corrección
        nota = next((n for n in recolectadas if n["url"] == m["url"]), None)
        if not nota:
            html = noticias._get(m["url"]) or ""
            mt = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', html) or re.search(r"<title>([^<]+)", html)
            tit = re.sub(r"\s+", " ", mt.group(1)).strip() if mt else m.get("titulo", "")
            nota = {"titulo": tit, "url": m["url"], "fuente": m["url"].split("/")[2].replace("www.", ""), "futbol": noticias.es_futbol(tit, m["url"])}
        nota = dict(nota)
        nota["correccion"] = (f"El editor marcó la versión anterior de este video como mala. Su comentario: «{m['motivo']}». Corregí exactamente eso. "
                              "Usá solo imágenes que muestren ESTE hecho; ninguna de otra noticia.")
        forzadas.append(nota)
        if nota not in todas:
            todas.append(nota)
        print(f"   rehago la misma nota: {nota['titulo'][:80]}")
    a.cantidad += len(forzadas)
    candidatas = buscadas[:1] if a.solo else forzadas + (ia.elegir(ia.filtrar_repetidas(_sin_descartadas(evitar_temas(todas)), previas_de(hist)), tend, min((a.cantidad - len(forzadas)) * 3, 12), leidas, previas_de(hist, 14)) if a.cantidad > len(forzadas) else [])
    elegidas, reserva = elegir_con_fotos(candidatas, todas, a.cantidad)
    cola = elegidas + reserva          # si una noticia se queda sin fotos reales, entra la siguiente
    cola = [n for n in cola if n in forzadas] + [n for n in cola if n not in forzadas]    # lo que pediste rehacer va primero
    print("Elegidas:")
    for n in elegidas:
        print(f"  - {'[F] ' if n['futbol'] else ''}{n['fuente']}: {n['titulo']}  -> {n.get('motivo', '')}")

    salida = os.path.join(RAIZ, "salida")
    shutil.rmtree(salida, ignore_errors=True)
    os.makedirs(salida)
    ok = 0
    for i, n in enumerate(cola, 1):
        if ok >= a.cantidad:
            break
        print(f"\n--- Video {i} (van {ok}/{a.cantidad}): {n['titulo']}")
        tmp = os.path.join(RAIZ, "tmp", f"v{i}")
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        try:
            ctx = noticias.leer_articulo(n["url"])
            rel = EXTRAS + [u for u in relacionadas_de(n, todas) if u not in EXTRAS]
            otras = []
            for u in rel[:6 if EXTRAS else 4]:              # cruce de fuentes: otros diarios sobre el mismo hecho
                if len(otras) >= (len(EXTRAS) + 1 if EXTRAS else 2):
                    break
                try:
                    t = noticias.leer_articulo(u)
                    if t and len(t) > 300:
                        otras.append(t[:1800])
                except Exception:
                    pass
            if len(ctx or "") < 500 and not otras and n.get("puntaje", 0) < 8:
                print("   información pobre (nota corta y sin otras fuentes): paso a la siguiente")
                continue
            if otras:
                ctx = (ctx or "") + "\n\nOTRAS FUENTES SOBRE EL MISMO HECHO (sirven para confirmar y completar datos; si una cifra difiere entre fuentes, usá la más prudente o decí 'según las primeras informaciones'; no inventes nada que no esté en ninguna):\n" + "\n---\n".join(otras)
                print(f"   cruce de fuentes: {len(otras)} nota(s) adicional(es)")
            pubs = []                                       # publicaciones de Instagram que los diarios incrustan en la nota
            try:
                for perma, _t in redes.publicaciones_de_la_nota(n["url"]):
                    pub = redes.leer_publicacion(perma)
                    if pub:
                        pubs.append(pub)
            except Exception as e:
                print("   ! redes:", e)
            if pubs:
                ctx = (ctx or "") + "\n\nPUBLICACIONES DE LA PROPIA PERSONA EN INSTAGRAM (fuente directa, citá lo que dijo si sirve):\n" + \
                      "\n".join(f"@{p['usuario']}: {p['texto']}" for p in pubs if p["texto"])
                print(f"   publicaciones de Instagram en la nota: {len(pubs)}")
            g = ia.guion(n, ctx, tanda, n["futbol"])
            if a.voz_base.startswith("run:") and a.frase_nueva:
                os.environ["FRASE_CLAVE"] = a.frase_nueva.split(".")[0].split()[-1]      # la última palabra (Whisper escribe los números en cifras)
            if a.voz_base.startswith("run:"):                # mismo guion de un video ya aprobado, con la cifra corregida
                g = guion_de_corrida(a.voz_base, a.frase_vieja, a.frase_nueva, g)
            fotos, resumen_fotos = imagenes.buscar(n["url"], g, os.path.join(tmp, "img"), 9, ia,
                                                   rel)
            try:
                clip = clips.buscar(n["url"], g["titulo"], g["guion"], os.path.join(tmp, "clip"), ia, imagenes)
            except Exception as e:
                clip = None
                print("   ! clips:", e)
            sin_reales = all(os.path.basename(f).startswith("tarjeta") for f in fotos)
            if sin_reales and clip and len(clips.CUADROS_OK) >= 3:
                # la nota no trae fotos pero sí un video aprobado: sus cuadros aprobados hacen de fotos
                paso = max(1, len(clips.CUADROS_OK) // 6)
                fotos = clips.CUADROS_OK[::paso][:6]
                resumen_fotos = f"{len(fotos)} cuadros del video de la nota"
                sin_reales = False
            if clip:
                fotos = fotos[:1] + [clip] + fotos[1:]
                resumen_fotos += ", 1 clip de video"
            if a.aportes:                                   # videos del editor: abren el video; su marca/usuario original queda a la vista
                import clips as _c
                propios = []
                for k, nom in enumerate([x.strip() for x in a.aportes.split(",") if x.strip()]):
                    src = os.path.join(RAIZ, "aportes", nom if nom.endswith(".mp4") else nom + ".mp4")
                    if os.path.exists(src):
                        w, h, d = _c._info(src)
                        dst = os.path.join(tmp, f"clip_propio{k}.mp4")
                        _c._vertical(src, 0.0, min(7.0, d - 0.1), dst, w, h)
                        propios.append(dst)
                if propios:
                    fotos = propios + [f for f in fotos if f not in propios]
                    resumen_fotos += f", {len(propios)} video(s) del editor"
                    sin_reales = False
            for k, pub in enumerate(pubs):                  # foto/video de esa publicación: van al principio, con crédito
                try:
                    if pub["video"] and redes.bajar(pub["video"], os.path.join(tmp, f"ig{k}.mp4")):
                        import clips as _cc
                        w_, h_, d_ = _cc._info(os.path.join(tmp, f"ig{k}.mp4"))
                        dst_ = os.path.join(tmp, f"ig{k}_v.mp4")
                        _cc._vertical(os.path.join(tmp, f"ig{k}.mp4"), 0.0, min(8.0, d_ - 0.1), dst_, w_, h_)
                        fotos = fotos[:1] + [dst_] + fotos[1:]
                        sin_reales = False
                    elif pub["imagen"] and redes.bajar(pub["imagen"], os.path.join(tmp, f"ig{k}.jpg")):
                        from PIL import Image as _Im, ImageOps as _Io
                        im_ = _Io.exif_transpose(_Im.open(os.path.join(tmp, f"ig{k}.jpg"))).convert("RGB")
                        dst_ = os.path.join(tmp, f"ig{k}_f.jpg")
                        imagenes.componer_vertical(im_, 0.5, imagenes.caja_segura(im_)).save(dst_, quality=94)
                        fotos = [dst_] + fotos
                        sin_reales = False
                    else:
                        continue
                    if pub["usuario"]:
                        g["descripcion"] = (g.get("descripcion", "") + f"\nImagen/video: @{pub['usuario']} (Instagram)").strip()
                    resumen_fotos += f", publicación de @{pub['usuario']}"
                except Exception as e:
                    print("   ! publicación de Instagram:", type(e).__name__, str(e)[:100])
            reales = [f for f in fotos if not os.path.basename(f).startswith("tarjeta")]
            if False:   # DESACTIVADO por pedido del editor: nunca material genérico ni de stock, solo imágenes de la noticia
                try:                                        # material de apoyo: clips de stock SOLO si la escena es genérica
                    qs = ia.broll(g["titulo"], g["guion"])
                    extra = clips.stock(qs, os.path.join(tmp, "stock"), 2) if qs else []
                    if extra:
                        fotos = fotos[:2] + extra[:1] + fotos[2:] + extra[1:]
                        resumen_fotos += f", {len(extra)} clip(s) de stock"
                        reales = reales + extra
                except Exception as e:
                    print("   ! clips de stock:", e)
            quedan = len(cola) - i
            if not sin_reales and len(reales) < int(os.getenv("MINFOTOS", "3")) and quedan > 0:
                print(f"   ! solo {len(reales)} imágenes/clips: video pobre, paso a la siguiente noticia")
                anotar_descartada(n["url"], f"{len(reales)} imágenes")
                continue
            if sin_reales:
                print("   ! sin fotos reales: descarto esta noticia y paso a la siguiente (no se hace video de colores vacíos)")
                anotar_descartada(n["url"], "sin fotos")
                continue
            n["motivo"] = (n.get("motivo", "") + f" | fotos: {resumen_fotos}").strip(" |")
            # la voz va DESPUÉS de confirmar que hay material: no se gasta cupo de voz en noticias que se descartan
            if a.voz_base:                                  # rehacer un video: se mantiene la voz que tenía
                _voz = g.get("voz_usada") or ""
            elif config.VOZ_PRUEBA_LIVIANOS and not n["futbol"] and not os.getenv("VOZ_MUJER") and g.get("tema_liviano") is True:
                _voz = config.VOZ_PRUEBA_LIVIANOS
            else:
                _voz = ""
            if _voz:
                os.environ["VOZ_FORZADA"] = _voz
            else:
                os.environ.pop("VOZ_FORZADA", None)
            g["voz_usada"] = _voz
            try:
                if a.voz_base and not a.voz_base.startswith("run:"):
                    g["guion"], palabras, dur = voz.parchar(os.path.join(RAIZ, "aportes", a.voz_base), a.frase_vieja, a.frase_nueva,
                                                           n["futbol"] and not os.getenv("VOZ_MUJER"), os.path.join(tmp, "voz.mp3"), contexto=(ctx or "") + "\n" + n["titulo"])
                else:
                    palabras, dur = voz.sintetizar(g["guion"], n["futbol"] and not os.getenv("VOZ_MUJER"), os.path.join(tmp, "voz.mp3"))
            finally:
                _avisar_voz(n["titulo"], a)
            if dur < 14:                                   # un audio de pocos segundos es un audio cortado: no se publica
                raise RuntimeError(f"audio demasiado corto ({dur:.1f}s) para el guion de {len(g['guion'].split())} palabras")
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
            if os.getenv("MUSICA"):
                try:
                    import musica
                    musica.mezclar(out, os.environ["MUSICA"], tmp)
                    print(f"   música de fondo: {os.environ['MUSICA']}")
                except Exception as e:
                    print("   ! música de fondo:", e)
            foto_portada = next((f for f in fotos if f.endswith(".jpg") and not os.path.basename(f).startswith("tarjeta")), None)
            ruta_portada = None
            if foto_portada:
                try:
                    ruta_portada = portada.crear(foto_portada, g.get("portada") or g["titulo"],
                                                 os.path.join(salida, f"{tanda}_{i:02d}_portada.jpg"))
                except Exception as e:
                    print("   ! portada:", e)
            print(f"   video listo: {out} ({render.duracion(out):.1f}s)")
            json.dump(g, open(os.path.join(salida, f"{tanda}_{i:02d}.json"), "w"), ensure_ascii=False, indent=1)
            anotar_titulo(n["titulo"])
            hist.append(n["url"])          # se anota ya: si Telegram falla después, esta noticia NO se repite
            guardar_hist(hist)
            if not a.sin_telegram:
                telegram.enviar_video(out, g["titulo"], g.get("descripcion", ""), g.get("hashtags", []), n["url"], n.get("motivo", ""), ruta_portada,
                                      g.get("texto_tiktok", ""), g.get("texto_instagram", ""))
            ok += 1
        except voz.VozNoDisponible as e:
            print(f"   ! la voz no salió bien, descarto esta noticia (no uso la voz de respaldo): {e}")
            if not a.sin_telegram:
                try:
                    telegram.enviar_texto(f"Descarté el video «{n['titulo'][:90]}»: la voz de Gemini no salió bien después de 3 tomas ({str(e)[:140]}). No usé la voz de respaldo; paso a la siguiente noticia.")
                except Exception:
                    pass
        except Exception:
            print("   ! ERROR en este video, sigo con el siguiente:")
            traceback.print_exc()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        guardar_hist(hist)

    print(f"\nListo: {ok}/{a.cantidad} videos")
    if not a.sin_telegram:
        try:
            telegram.enviar_texto(f"Tanda de {tanda}: {ok} de {a.cantidad} videos listos.")
        except Exception as e:
            print("   ! no pude enviar el resumen:", e)
    if ok > 0 and cantidad_base > 0 and not a.solo and not a.sin_telegram:
        marcar_tanda(tanda)
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
