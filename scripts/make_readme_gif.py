"""README 첫 화면용 움직이는 그림(docs/readme-demo.gif) 만들기 — 작동 원리 영상에서 핵심 장면만 뽑는다.

사용: uv run --with playwright python scripts/make_readme_gif.py
  (처음 한 번: uv run --with playwright playwright install chromium)

영상 페이지(docs/how-it-works.html)를 헤드리스 브라우저로 열고, 장면마다 재생 위치를 옮겨(seek) 화면(#screen,
자막 포함)을 찍은 뒤 Pillow로 GIF를 만든다. 소리는 없다. 영상이 바뀌면 다시 돌린다.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "how-it-works.html"
OUT = ROOT / "docs" / "readme-demo.gif"

# (장면 번호(1부터), 찍을 길이(초, 장면 시간)) — 앞부분 애니메이션이 끝날 만큼
SCENES = [(1, 13), (4, 12), (7, 12), (8, 10), (9, 12), (10, 12), (13, 14)]
STEP = 0.4        # 장면 시간 몇 초마다 한 장
FRAME_MS = 270    # GIF 한 장 보여 주는 시간 → 장면 시간 약 1.5배속(자막을 읽을 수 있게)
HOLD_MS = 1800    # 장면 끝 장면 멈춤
WIDTH = 880


def main() -> int:
    frames: list[tuple[Image.Image, int]] = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
        pg.goto(PAGE.as_uri())
        pg.wait_for_function("window.__motion && window.__motion.total() > 0")
        pg.evaluate("document.getElementById('bigplay').hidden = true")
        el = pg.locator("#screen")
        for n, span in SCENES:
            start = pg.evaluate(f"window.__motion.starts()[{n - 1}]")
            t = 0.2
            while t <= span + 1e-6:
                pg.evaluate(f"window.__motion.seek({start + t})")
                pg.wait_for_timeout(60)  # 다음 그리기(requestAnimationFrame)
                img = Image.open(io.BytesIO(el.screenshot())).convert("RGB")
                img = img.resize((WIDTH, round(img.height * WIDTH / img.width)), Image.LANCZOS)
                frames.append((img, FRAME_MS))
                t += STEP
            frames[-1] = (frames[-1][0], HOLD_MS)
        b.close()

    # 모든 장에 같은 팔레트(깜빡임 방지)
    sheet = Image.new("RGB", (WIDTH, frames[0][0].height * 6))
    for i, k in enumerate(range(0, len(frames), max(1, len(frames) // 6))):
        if i < 6:
            sheet.paste(frames[k][0], (0, i * frames[0][0].height))
    pal = sheet.quantize(colors=128, method=Image.Quantize.MEDIANCUT)
    q = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f, _ in frames]
    q[0].save(OUT, save_all=True, append_images=q[1:], duration=[d for _, d in frames], loop=0, optimize=True)
    total = sum(d for _, d in frames) / 1000
    print(f"만들었습니다: {OUT} · {len(frames)}장 · {total:.0f}초 · {OUT.stat().st_size / 1e6:.1f}MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
