"""desktop/app.ico ni yaratadi (Pillow kerak)."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((8, 8, S - 8, S - 8), radius=56, fill=(155, 63, 55, 255))
try:
    font = ImageFont.truetype("arialbd.ttf", 150)
except OSError:
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 150)
    except OSError:
        font = ImageFont.load_default()
d.text((S / 2, S / 2 + 6), "G", font=font, fill=(255, 248, 245, 255), anchor="mm")
out = Path(__file__).resolve().parent.parent / "desktop" / "app.ico"
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("yaratildi:", out)
