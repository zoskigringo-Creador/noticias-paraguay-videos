"""Crea la marca de agua assets/marca.png a partir del nombre del canal.  Uso: python tools/crear_marca.py "NOMBRE" [logo.png]
Si pasás un logo propio (PNG), se usa ese en vez del texto."""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
nombre = (sys.argv[1] if len(sys.argv) > 1 else "MI CANAL").upper()
destino = os.path.join(RAIZ, "assets", "marca.png")
if len(sys.argv) > 2:
    im = Image.open(sys.argv[2]).convert("RGBA")
    im.thumbnail((260, 260))
else:
    f = ImageFont.truetype(os.path.join(RAIZ, "assets", "fonts", "Poppins-Bold.ttf"), 44)
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    w = int(tmp.textlength(nombre, font=f))
    im = Image.new("RGBA", (w + 60, 80), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, 79), 14, fill=(255, 212, 0, 235))
    d.text((30, 11), nombre, font=f, fill=(14, 14, 16, 255))
im.putalpha(im.getchannel("A").point(lambda v: int(v * 0.85)))
im.save(destino)
print("Marca creada:", destino, im.size)
