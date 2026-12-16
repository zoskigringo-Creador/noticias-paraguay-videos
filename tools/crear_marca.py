"""Marca de agua sutil (solo texto, sin caja) -> assets/marca.png.  Uso: python tools/crear_marca.py "Ñandú Noticias" """
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
nombre = sys.argv[1] if len(sys.argv) > 1 else "Ñandú Noticias"
f = ImageFont.truetype(os.path.join(RAIZ, "assets", "fonts", "Poppins-Bold.ttf"), 34)
m = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
w = int(m.textlength(nombre, font=f))
im = Image.new("RGBA", (w + 40, 70), (0, 0, 0, 0))
sombra = Image.new("RGBA", im.size, (0, 0, 0, 0))
ImageDraw.Draw(sombra).text((22, 16), nombre, font=f, fill=(0, 0, 0, 170))
im.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(3)))
d = ImageDraw.Draw(im)
d.text((20, 14), nombre, font=f, fill=(255, 255, 255, 200))
d.ellipse((2, 27, 12, 37), fill=(255, 212, 0, 230))
im.save(os.path.join(RAIZ, "assets", "marca.png"))
print("marca lista", im.size)
