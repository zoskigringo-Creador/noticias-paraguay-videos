"""Publica en Instagram (Reels) los videos que aprobaste respondiendo 'ok' en Telegram. Solo librería estándar.
Video: se sube directo a Meta (carga reanudable). Portada: se aloja unos segundos en la rama temporal 'ig-tmp' (se borra al terminar)."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import bandeja

V = "v23.0"
GRAPH = f"https://graph.facebook.com/{V}"
REPO = os.environ.get("GITHUB_REPOSITORY", "zoskigringo-Creador/noticias-paraguay-videos")


class ErrorIG(Exception):
    pass


def _tok():
    return os.environ["IG_ACCESS_TOKEN"].strip()


def _uid():
    return os.environ["IG_USER_ID"].strip()


def _pedir(req, timeout=120):
    try:
        return json.load(urllib.request.urlopen(req, timeout=timeout))
    except urllib.error.HTTPError as e:
        cuerpo = ""
        try:
            cuerpo = e.read().decode("utf-8", "replace")
            j = json.loads(cuerpo)
            er = j.get("error", {}) if isinstance(j, dict) else {}
            di = j.get("debug_info", {}) if isinstance(j, dict) else {}
            msg = " ".join(str(x) for x in (er.get("error_user_title"), er.get("error_user_msg"), er.get("message"), di.get("message"), di.get("type")) if x)
        except Exception:
            msg = ""
        print("   ! respuesta de Meta:", e.code, (cuerpo or "")[:400])
        raise ErrorIG(f"Meta respondió {e.code}: {(msg or cuerpo or 'sin detalle')[:250]}")
    except Exception as e:
        raise ErrorIG(f"no pude hablar con Meta ({type(e).__name__})")


def ig_post(ruta, **params):
    params["access_token"] = _tok()
    return _pedir(urllib.request.Request(f"{GRAPH}/{ruta}", data=urllib.parse.urlencode(params).encode()))


def ig_get(ruta, **params):
    params["access_token"] = _tok()
    return _pedir(urllib.request.Request(f"{GRAPH}/{ruta}?{urllib.parse.urlencode(params)}"))


def decir(texto):
    try:
        bandeja.telegram("sendMessage", chat_id=bandeja._chat(), text=texto[:4000], disable_web_page_preview="true")
    except Exception as e:
        print("   ! no pude avisar por Telegram:", type(e).__name__)


def bajar_archivos(origen, destino):
    """Trae del artefacto 'videos' de la corrida que generó el video el mp4 y la portada. Devuelve (ruta_video, ruta_portada|None)."""
    run_id = origen.get("run_id")
    if not run_id or not origen.get("video"):
        raise ErrorIG("este video es de antes de que existiera la publicación automática; subilo a mano")
    sal = subprocess.run(["gh", "api", f"repos/{REPO}/actions/runs/{run_id}/artifacts", "--jq", '.artifacts[]|select(.name=="videos" and .expired==false)|.id'],
                         capture_output=True, text=True)
    aid = (sal.stdout.split() or [""])[0]
    if not aid:
        raise ErrorIG("los videos de esa corrida ya no están disponibles (se guardan 3 días); subilo a mano")
    zpath = os.path.join(destino, "v.zip")
    with open(zpath, "wb") as f:
        r = subprocess.run(["gh", "api", f"repos/{REPO}/actions/artifacts/{aid}/zip"], stdout=f, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise ErrorIG("no pude bajar el video guardado de GitHub")
    with zipfile.ZipFile(zpath) as z:
        z.extractall(destino)
    def buscar(nombre):
        for base, _, fs in os.walk(destino):
            if nombre in fs:
                return os.path.join(base, nombre)
    video = buscar(origen["video"])
    if not video:
        raise ErrorIG("no encontré el archivo del video en la copia guardada")
    return video, (buscar(origen["portada"]) if origen.get("portada") else None)


def alojar_archivos(rutas):
    """Sube archivos a la rama temporal ig-tmp (un solo commit, sin historial) y devuelve sus URL públicas directas."""
    d = tempfile.mkdtemp()
    nombres = []
    try:
        for r in rutas:
            n = f"{int(time.time())}_{len(nombres)}_{os.path.basename(r)}"
            shutil.copy(r, os.path.join(d, n))
            nombres.append(n)
        tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
        for c in (["init", "-q", "-b", "ig-tmp"], ["config", "user.name", "bot-noticias"], ["config", "user.email", "bot@users.noreply.github.com"],
                  ["add", "."], ["commit", "-q", "-m", "archivos temporales"],
                  ["push", "-q", "-f", f"https://x-access-token:{tok}@github.com/{REPO}.git", "ig-tmp"]):
            r = subprocess.run(["git", "-C", d] + c, capture_output=True, text=True)
            if r.returncode != 0:
                raise ErrorIG("no pude alojar los archivos temporalmente")
    finally:
        shutil.rmtree(d, ignore_errors=True)
    urls = [f"https://raw.githubusercontent.com/{REPO}/ig-tmp/{n}" for n in nombres]
    for url in urls:
        for _ in range(12):
            try:
                if urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=15).status == 200:
                    break
            except Exception:
                pass
            time.sleep(5)
        else:
            raise ErrorIG("el archivo alojado no quedó accesible")
    return urls


def alojar_portada(ruta):
    return alojar_archivos([ruta])[0]


def borrar_portada():
    subprocess.run(["gh", "api", "-X", "DELETE", f"repos/{REPO}/git/refs/heads/ig-tmp"], capture_output=True)


def _ficha(video):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,profile,width,height,r_frame_rate,pix_fmt,sample_rate,channels,bit_rate:format=duration,size,bit_rate",
                            "-of", "compact=p=0", video], capture_output=True, text=True)
        print("   ficha del video:\n" + "\n".join("     " + x for x in r.stdout.strip().splitlines()))
    except Exception as e:
        print("   (sin ficha:", type(e).__name__, ")")


def _esperar(cont):
    for _ in range(60):                                   # hasta ~10 minutos procesando
        st = ig_get(cont, fields="status_code,status")
        estado = st.get("status_code", "")
        if estado == "FINISHED":
            return
        if estado in ("ERROR", "EXPIRED"):
            raise ErrorIG(f"Instagram no pudo procesar el video ({st.get('status', estado)})")
        time.sleep(10)
    raise ErrorIG("Instagram tardó demasiado en procesar el video")


def _params(texto, portada_url, **extra):
    params = {"media_type": "REELS", "caption": texto, "share_to_feed": "true", "is_ai_generated": "true", **extra}
    if portada_url:
        params["cover_url"] = portada_url
    return params


def _crear_contenedor(params):
    try:
        return ig_post(f"{_uid()}/media", **params)["id"]
    except ErrorIG as e:
        if "ai_generated" not in str(e).lower():
            raise
        print("   ! Instagram no aceptó la etiqueta de IA; publico sin ella:", e)
        params = {k: v for k, v in params.items() if k != "is_ai_generated"}
        decir("Aviso: Instagram no aceptó la etiqueta de IA por API en este video; agregala a mano (Editar, Etiqueta de IA).")
        return ig_post(f"{_uid()}/media", **params)["id"]


def publicar_reel(video, portada_url, texto, portada_ruta=None):
    _ficha(video)
    cont = _crear_contenedor(_params(texto, portada_url, upload_type="resumable"))
    datos = open(video, "rb").read()
    req = urllib.request.Request(f"https://rupload.facebook.com/ig-api-upload/{V}/{cont}", data=datos, method="POST",
                                 headers={"Authorization": f"OAuth {_tok()}", "offset": "0", "file_size": str(len(datos))})
    try:
        res = _pedir(req, timeout=300)
        if not res.get("success", True):
            raise ErrorIG("Instagram no aceptó la subida del video")
        _esperar(cont)
    except ErrorIG as e:
        print("   ! la subida directa falló:", e, "-> pruebo pasando el video por enlace")
        urls = alojar_archivos([video] + ([portada_ruta] if portada_ruta else []))
        cont = _crear_contenedor(_params(texto, urls[1] if portada_ruta else None, video_url=urls[0]))
        _esperar(cont)
    return ig_post(f"{_uid()}/media_publish", creation_id=cont)["id"]


def _fb_pagina():
    """Devuelve (page_id, nombre, token_de_pagina) de la página a la que el usuario del sistema tiene acceso."""
    tok = os.environ["FB_ACCESS_TOKEN"].strip()
    r = _pedir(urllib.request.Request(f"{GRAPH}/me/accounts?" + urllib.parse.urlencode({"fields": "id,name,access_token", "access_token": tok})))
    paginas = r.get("data", [])
    if not paginas:
        raise ErrorIG("el token de Facebook no ve ninguna página (falta asignarle la página al usuario del sistema)")
    pid = os.environ.get("FB_PAGE_ID", "").strip()
    elegida = None
    for pg in paginas:
        if pid and pg["id"] == pid:
            elegida = pg
    if not elegida:
        for pg in paginas:
            n = pg.get("name", "").lower()
            if "ñandú" in n or "nandu" in n or "ñandu" in n:
                elegida = pg
                break
    elegida = elegida or paginas[0]
    return elegida["id"], elegida.get("name", ""), elegida["access_token"]


def publicar_reel_facebook(video, texto):
    pid, nombre, ptok = _fb_pagina()
    def post(ruta, **params):
        params["access_token"] = ptok
        return _pedir(urllib.request.Request(f"{GRAPH}/{ruta}", data=urllib.parse.urlencode(params).encode()))
    ini = post(f"{pid}/video_reels", upload_phase="start")
    vid, url_subida = ini["video_id"], ini["upload_url"]
    datos = open(video, "rb").read()
    req = urllib.request.Request(url_subida, data=datos, method="POST",
                                 headers={"Authorization": f"OAuth {ptok}", "offset": "0", "file_size": str(len(datos))})
    res = _pedir(req, timeout=300)
    if not res.get("success", True):
        raise ErrorIG("Facebook no aceptó la subida del video")
    fin = dict(upload_phase="finish", video_id=vid, video_state="PUBLISHED", description=texto[:2200])
    etiquetado = False
    for extra in ({"is_ai_generated": "true"}, {"video_labels": json.dumps(["LABELED_AI_GENERATED"])}, {}):
        try:
            post(f"{pid}/video_reels", **fin, **extra)
            etiquetado = bool(extra)
            break
        except ErrorIG as e:
            if not extra:
                raise
            print("   ! Facebook no aceptó", list(extra), ":", e)
    if not etiquetado:
        decir("Aviso: Facebook no aceptó la etiqueta de IA por API en este video; agregala a mano en la publicación.")
    link = ""
    for _ in range(30):                                   # hasta ~5 minutos procesando
        try:
            st = _pedir(urllib.request.Request(f"{GRAPH}/{vid}?" + urllib.parse.urlencode({"fields": "status,permalink_url", "access_token": ptok})))
        except ErrorIG:
            st = {}
        fase = (st.get("status") or {}).get("video_status", "")
        link = st.get("permalink_url", link)
        if fase == "ready":
            break
        if fase == "error":
            raise ErrorIG("Facebook no pudo procesar el video")
        time.sleep(10)
    if link.startswith("/"):
        link = "https://www.facebook.com" + link
    return vid, nombre, link


def _con_portada(video, portada):
    """TikTok usa el PRIMER fotograma como portada (Windsor no deja elegir otra). Se antepone la portada como un destello de ~0,2 s."""
    if not portada or not os.path.exists(portada):
        return video
    sal = video + ".tt.mp4"
    try:
        r = _ffmpeg_portada(video, portada, sal)
    except FileNotFoundError:
        print("   ! ffmpeg no está instalado: TikTok sin portada")
        return video
    if r.returncode != 0:
        print("   ! no pude poner la portada al video de TikTok:", r.stderr[-200:])
        return video
    return sal


def _ffmpeg_portada(video, portada, sal):
    return subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30", "-t", "0.2", "-i", portada, "-i", video,
                        "-filter_complex", "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p[c];"
                        "[1:v]scale=1080:1920,setsar=1,fps=30,format=yuv420p[v];[c][v]concat=n=2:v=1:a=0[o];[1:a]adelay=200|200[a]",
                        "-map", "[o]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k", sal],
                       capture_output=True, text=True)


def publicar_tiktok(video, texto, portada=None):
    """TikTok vía Windsor (create_video_post). Mientras TikTok no apruebe la app de Windsor, el video queda PRIVADO: hay que ponerlo público desde la app."""
    clave = os.environ.get("WINDSOR_API_KEY", "").strip()
    cuenta = os.environ.get("WINDSOR_TIKTOK_ACCOUNT", "_00002aHk-U81C7n4RDABSQY7JLdZfHwIEvh").strip()
    video = _con_portada(video, portada)
    url = alojar_archivos([video])[0]            # Windsor necesita un enlace público directo al mp4
    cuerpo = json.dumps({"account": cuenta, "action": "create_video_post",
                         "params": {"video_url": url, "caption": texto[:2200], "is_ai_generated": True}}).encode()
    req = urllib.request.Request("https://connectors.windsor.ai/tiktok_organic/actions?" + urllib.parse.urlencode({"api_key": clave}),
                                 data=cuerpo, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read().decode("utf-8", "replace")[:600]
    except urllib.error.HTTPError as e:
        raise ErrorIG("Windsor/TikTok respondió %s: %s" % (e.code, e.read().decode("utf-8", "replace")[:300]))


def main():
    pend = bandeja.aprobaciones_pendientes()
    if not pend:
        print("no hay aprobaciones pendientes")
        return
    apro = bandeja._json(bandeja.APROBACIONES, {"items": []})
    for item in apro["items"]:
        if item.get("estado") != "pendiente":
            continue
        titulo = item.get("titulo", "")[:90]
        item["estado"] = "publicando"
        bandeja._guardar(bandeja.APROBACIONES, apro)
        decir(f"Recibí tu aprobación. Publico en Instagram: «{titulo}». Puede tardar unos minutos.")
        d = tempfile.mkdtemp()
        try:
            origen = item.get("origen") or {}
            video, portada = bajar_archivos(origen, d)
            url_portada = alojar_portada(portada) if portada else None
            texto = origen.get("ig", "") or titulo
            if not item.get("media_id"):
                media = publicar_reel(video, url_portada, texto, portada)
                item["estado"] = "publicado"
                item["media_id"] = media
                bandeja._guardar(bandeja.APROBACIONES, apro)
                try:
                    link = ig_get(media, fields="permalink").get("permalink", "")
                except ErrorIG:
                    link = ""
                decir(f"Publicado en Instagram: «{titulo}»\n{link}")
            if os.environ.get("FB_ACCESS_TOKEN", "").strip() and not item.get("fb_id"):
                try:
                    fid, nombre, flink = publicar_reel_facebook(video, texto)
                    item["fb_id"] = fid
                    bandeja._guardar(bandeja.APROBACIONES, apro)
                    decir(f"Publicado en Facebook ({nombre}): «{titulo}»\n{flink}")
                except Exception as e:
                    item["fb_error"] = str(e)[:250]
                    bandeja._guardar(bandeja.APROBACIONES, apro)
                    decir(f"Instagram salió bien, pero en Facebook no pude publicar «{titulo}»: {e}. No repitas el ok (se duplicaría Instagram); avisale a Claude.")
            if os.environ.get("WINDSOR_API_KEY", "").strip() and not item.get("tt_ok"):
                try:
                    resp = publicar_tiktok(video, (origen.get("tiktok") or origen.get("ig", "") or titulo), portada)
                    item["tt_ok"] = True
                    bandeja._guardar(bandeja.APROBACIONES, apro)
                    decir(f"Enviado a TikTok: «{titulo}». Por ahora TikTok lo deja en PRIVADO: abrí la app de TikTok y cambialo a público.")
                    print("   TikTok/Windsor:", resp)
                except Exception as e:
                    item["tt_error"] = str(e)[:250]
                    bandeja._guardar(bandeja.APROBACIONES, apro)
                    decir(f"En TikTok no pude publicar «{titulo}»: {e}. No repitas el ok; avisale a Claude.")
        except ErrorIG as e:
            item["estado"] = "error"
            item["detalle"] = str(e)[:300]
            bandeja._guardar(bandeja.APROBACIONES, apro)
            decir(f"No pude publicar «{titulo}» en Instagram: {e}. Respondé «ok» de nuevo al video para reintentar.")
        except Exception as e:
            item["estado"] = "error"
            item["detalle"] = f"{type(e).__name__}: {str(e)[:200]}"
            bandeja._guardar(bandeja.APROBACIONES, apro)
            decir(f"No pude publicar «{titulo}» en Instagram por un error inesperado ({type(e).__name__}). Respondé «ok» de nuevo para reintentar.")
        finally:
            shutil.rmtree(d, ignore_errors=True)
            borrar_portada()


def solo_tiktok(titulo_parte):
    """Manual: manda a TikTok un video ya aprobado y publicado en IG/FB (busca por parte del título)."""
    apro = bandeja._json(bandeja.APROBACIONES, {"items": []})
    for item in reversed(apro["items"]):
        if titulo_parte.lower() in item.get("titulo", "").lower() and not item.get("tt_ok"):
            d = tempfile.mkdtemp()
            try:
                origen = item.get("origen") or {}
                video, portada = bajar_archivos(origen, d)
                resp = publicar_tiktok(video, origen.get("ig", "") or item.get("titulo", ""), portada)
                item["tt_ok"] = True
                bandeja._guardar(bandeja.APROBACIONES, apro)
                decir(f"Enviado a TikTok: «{item.get('titulo','')[:90]}». TikTok lo deja en PRIVADO: abrí la app y cambialo a público.")
                print("   TikTok/Windsor:", resp)
            except Exception as e:
                decir(f"En TikTok no pude publicar «{item.get('titulo','')[:90]}»: {e}")
                raise
            finally:
                shutil.rmtree(d, ignore_errors=True)
                borrar_portada()
            return
    print("no encontré ese video sin enviar a TikTok")


def vista_previa_tiktok(titulo_parte):
    """Arma la versión de TikTok (con la portada como primer destello) SIN publicar, y la deja en la rama 'preview-tt' para verla."""
    apro = bandeja._json(bandeja.APROBACIONES, {"items": []})
    for item in reversed(apro["items"]):
        if titulo_parte.lower() in item.get("titulo", "").lower():
            d = tempfile.mkdtemp()
            origen = item.get("origen") or {}
            video, portada = bajar_archivos(origen, d)
            tt = _con_portada(video, portada)
            ch = tempfile.mkdtemp()
            shutil.copy(tt, os.path.join(ch, "tiktok_preview.mp4"))
            tok = os.environ.get("GH_TOKEN", "")
            for c in (["init", "-q", "-b", "preview-tt"], ["config", "user.name", "bot"], ["config", "user.email", "b@users.noreply.github.com"],
                      ["add", "."], ["commit", "-q", "-m", "preview"], ["push", "-q", "-f", f"https://x-access-token:{tok}@github.com/{REPO}.git", "preview-tt"]):
                subprocess.run(["git", "-C", ch] + c, check=True)
            print("preview lista en rama preview-tt")
            return
    print("no encontré ese video")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 2 and sys.argv[1] == "--preview-tiktok":
        vista_previa_tiktok(sys.argv[2])
    elif len(sys.argv) > 2 and sys.argv[1] == "--solo-tiktok":
        solo_tiktok(sys.argv[2])
    else:
        main()
