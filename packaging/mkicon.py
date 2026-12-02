"""Generate the TouchUp Studio app icon with Pillow.

Usage: mkicon.py <out.png> [<out-256.png>]
"""
import math
import sys

from PIL import Image, ImageDraw, ImageFilter

OUT = sys.argv[1] if len(sys.argv) > 1 else "touchup-studio.png"
OUT_SMALL = sys.argv[2] if len(sys.argv) > 2 else None

S = 512
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

# --- rounded-square gradient background -------------------------------------
grad = Image.new("RGBA", (S, S), (0, 0, 0, 0))
gd = ImageDraw.Draw(grad)
top = (76, 141, 255)      # #4c8dff
bottom = (180, 108, 255)  # #b46cff
for y in range(S):
    t = y / (S - 1)
    r = int(top[0] + (bottom[0] - top[0]) * t)
    g = int(top[1] + (bottom[1] - top[1]) * t)
    b = int(top[2] + (bottom[2] - top[2]) * t)
    gd.line((0, y, S, y), fill=(r, g, b, 255))

mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((16, 16, S - 16, S - 16), radius=110, fill=255)
img.paste(grad, (0, 0), mask)

d = ImageDraw.Draw(img)
d.rounded_rectangle((16, 16, S - 16, S - 16), radius=110, outline=(255, 255, 255, 60), width=4)

# --- glossy top sheen --------------------------------------------------------
sheen = Image.new("RGBA", (S, S), (0, 0, 0, 0))
sd = ImageDraw.Draw(sheen)
sd.rounded_rectangle((28, 28, S - 28, 220), radius=100, fill=(255, 255, 255, 34))
img.alpha_composite(sheen.filter(ImageFilter.GaussianBlur(6)))
d = ImageDraw.Draw(img)

# --- play triangle -----------------------------------------------------------
cx, cy = S // 2 + 6, S // 2
size = 150
tri = [(cx - size // 2 + 6, cy - size), (cx - size // 2 + 6, cy + size), (cx + size, cy)]
d.polygon([(x + 10, y + 12) for x, y in tri], fill=(20, 20, 40, 90))
d.polygon(tri, fill=(255, 255, 255, 255))


def sparkle(cx, cy, r, color):
    pts = []
    for i in range(8):
        ang = math.pi / 4 * i
        rad = r if i % 2 == 0 else r * 0.36
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    d.polygon(pts, fill=color)


sparkle(S - 128, 126, 54, (255, 214, 102, 255))
sparkle(112, S - 120, 30, (255, 255, 255, 210))
d.rounded_rectangle((16, 16, S - 16, S - 16), radius=110, outline=(20, 26, 40, 120), width=2)

img.save(OUT)
if OUT_SMALL:
    img.resize((256, 256), Image.LANCZOS).save(OUT_SMALL)
print("icon written:", OUT)
