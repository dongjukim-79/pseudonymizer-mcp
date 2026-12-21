"""512×512 아이콘(icon.png): 둥근 사각형 안의 ⟦ ⟧ 괄호와 가운데 점."""
from pathlib import Path

from PIL import Image, ImageDraw

S = 512
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((16, 16, S - 16, S - 16), radius=110, fill=(47, 93, 138, 255))
w = 26
for x0, sgn in ((150, 1), (S - 150, -1)):  # 이중 대괄호
    for off in (0, 40):
        x = x0 + sgn * off
        d.line([(x + sgn * 50, 140), (x, 140), (x, S - 140), (x + sgn * 50, S - 140)], fill="white", width=w, joint="curve")
d.ellipse((S / 2 - 34, S / 2 - 34, S / 2 + 34, S / 2 + 34), fill=(255, 214, 102, 255))
img.save(Path(__file__).resolve().parents[1] / "icon.png")
