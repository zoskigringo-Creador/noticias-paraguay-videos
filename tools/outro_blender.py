"""Cierre 3D de 2,4 s con el logo (Blender como módulo de Python). Se renderiza UNA vez y se reutiliza: assets/outro.mp4
Uso: python tools/outro_blender.py [frame_unico]   (con un número renderiza solo ese fotograma, para probar)"""
import math
import os
import subprocess
import sys

import bpy

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUENTE = os.path.join(RAIZ, "assets", "fonts", "Poppins-Bold.ttf")
TMP = "/tmp/outro_frames"
FPS, NF = 30, 72
AM = (0.9, 0.5, 0.0, 1)      # amarillo de marca (#FFD400) en lineal aprox.
SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" width="10cm" height="10cm">
<path d="M 140 560 C 150 470 250 420 350 430 C 410 436 460 462 492 498 C 508 430 520 330 548 268 C 566 230 596 208 640 208 L 722 230 C 738 236 738 252 722 257 L 654 264 C 634 272 622 292 616 322 C 604 382 604 442 614 500 C 648 560 626 626 562 664 C 482 706 330 706 248 656 C 186 624 138 604 140 560 Z" fill="#000"/>
<path d="M 118 548 C 70 520 50 470 62 430 C 100 470 130 500 160 520 Z" fill="#000"/>
<path d="M 388 690 L 412 692 L 392 836 L 350 898 L 330 886 L 372 826 Z" fill="#000"/>
<path d="M 392 836 L 428 896 L 408 906 L 372 846 Z" fill="#000"/>
<path d="M 478 690 L 502 688 L 534 826 L 516 898 L 494 892 L 508 830 Z" fill="#000"/>
<path d="M 524 828 L 566 884 L 548 898 L 508 846 Z" fill="#000"/>
</svg>"""

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = 16
sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1080, 1920, 100
sc.render.fps = FPS
sc.frame_start, sc.frame_end = 0, NF - 1
sc.view_settings.view_transform = "Standard"
sc.render.image_settings.file_format = "PNG"

# fondo
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0.012, 0.012, 0.014, 1)
w.node_tree.nodes["Background"].inputs[1].default_value = 0.6

def material(color, rough=0.28, metal=0.0):
    m = bpy.data.materials.new("m"); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = color
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return m

# marca: SVG -> curvas -> extrusión
svg_path = "/tmp/pajaro.svg"
open(svg_path, "w").write(SVG)
bpy.ops.preferences.addon_enable(module="io_curve_svg")
bpy.ops.import_curve.svg(filepath=svg_path)
curvas = [o for o in bpy.context.scene.objects if o.type == "CURVE"]
for o in curvas:
    o.data.extrude = 0.06
    o.data.bevel_depth = 0.012
    o.data.bevel_resolution = 3
    o.data.materials.clear(); o.data.materials.append(material(AM, 0.25, 0.1))
pivote = bpy.data.objects.new("pivote", None); sc.collection.objects.link(pivote)
bpy.ops.object.select_all(action="DESELECT")
for o in curvas:
    o.select_set(True)
bpy.context.view_layer.objects.active = curvas[0]
bpy.ops.object.join()
ave = bpy.context.view_layer.objects.active
bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY", center="BOUNDS")
ave.location = (0, 0, 0)
ave.rotation_euler = (math.radians(90), 0, 0)
dim = max(ave.dimensions)
esc0 = 2.2 / dim
ave.scale = (esc0, esc0, esc0)
ave.parent = pivote
pivote.location = (0, 0.0, 1.55)

def texto(cuerpo, tam, color, y, x=0.0):
    c = bpy.data.curves.new("t", "FONT"); c.body = cuerpo; c.size = tam; c.extrude = 0.025
    c.font = bpy.data.fonts.load(FUENTE); c.align_x = "CENTER"
    o = bpy.data.objects.new("t", c); sc.collection.objects.link(o)
    o.rotation_euler = (math.radians(90), 0, 0)
    o.location = (x, 0, y)
    c.materials.append(material(color, 0.35))
    return o
t1 = texto("ÑANDÚ", 0.78, (0.8, 0.8, 0.8, 1), -0.95)
t2 = texto("NOTICIAS", 0.46, AM, -1.75)

# cámara y luces
cam_d = bpy.data.cameras.new("c"); cam_d.lens = 62
cam = bpy.data.objects.new("c", cam_d); sc.collection.objects.link(cam); sc.camera = cam
cam.location = (0, -10.8, -0.1); cam.rotation_euler = (math.radians(90), 0, 0)
for nombre, loc, en, tam in (("k", (3.5, -5, 4), 520, 4), ("r", (-4, -3, 2), 260, 3), ("f", (0, -6, -2), 90, 5)):
    l = bpy.data.lights.new(nombre, "AREA"); l.energy = en; l.size = tam
    o = bpy.data.objects.new(nombre, l); o.location = loc; sc.collection.objects.link(o)
    o.rotation_euler = (math.radians(75), 0, math.radians(20 if loc[0] > 0 else -20))

def suave(x):
    x = max(0.0, min(1.0, x)); return 1 - (1 - x) ** 3
def animar(f):
    a = suave(f / 22)
    pivote.scale = (0.35 + 0.65 * a,) * 3
    pivote.rotation_euler = (0, 0, math.radians((1 - a) * -75 + 6 * math.sin(f / 14)))
    pivote.location.z = 1.55 + 0.5 * (1 - a)
    b = suave((f - 12) / 16)
    t1.location.x = -3 * (1 - b); t1.location.z = -0.95
    c = suave((f - 22) / 14)
    t2.location.x = 3 * (1 - c)
    for t, v in ((t1, b), (t2, c)):
        t.scale = (v + 0.001,) * 3 if False else (1, 1, 1)
        t.hide_render = v <= 0.01
    fade = 1.0 - suave((f - (NF - 5)) / 5) * 0.0
    return fade

os.makedirs(TMP, exist_ok=True)
solo = int(sys.argv[1]) if len(sys.argv) > 1 else None
FIN_ANIM = 40
frames = [solo] if solo is not None else range(FIN_ANIM + 1)
for f in frames:
    if solo is None and os.path.exists(f"{TMP}/f{f:03d}.png"):
        continue                      # ya renderizado (permite retomar)
    animar(f)
    sc.render.filepath = f"{TMP}/f{f:03d}.png"
    bpy.ops.render.render(write_still=True)
    print("frame", f, flush=True)
if solo is None:
    for f in range(FIN_ANIM + 1, NF):
        import shutil
        shutil.copy(f"{TMP}/f{FIN_ANIM:03d}.png", f"{TMP}/f{f:03d}.png")
    salida = os.path.join(RAIZ, "assets", "outro.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", f"{TMP}/f%03d.png", "-c:v", "libx264",
                    "-crf", "14", "-preset", "slow", "-pix_fmt", "yuv420p", "-r", str(FPS), salida], check=True)
    print("listo", salida)
