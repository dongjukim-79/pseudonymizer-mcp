"""모션그래픽 빌드: 원고(docs/motion/<이름>.src.html) → docs/<이름>.html 한 파일.

- how-it-works(작동 원리, 기본): 대본 docs/motion/narration.json, 음성 docs/motion/audio/, 남성(charon)이 기본
- intro(소개): 대본 docs/motion/intro.narration.json, 음성 docs/motion/audio-intro/, 남성(charon)이 기본

- narration.json의 text → 해설·자막(NARR)
- docs/motion/audio/<목소리>/scene_<n>.m4a + durations.json → AUDIO(data URI)  (없으면 소리 없이)
- Pretendard(OFL) 400·600·700을 쓰인 글자만 잘라 woff2로 넣는다(로컬 ~/Library/Fonts 필요)

사용: uv run --with fonttools --with brotli python scripts/build_motion.py [intro]
원고는 손대지 않고 결과물만 새로 만든다.
"""

from __future__ import annotations

import base64
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 이름 → (원고, 대본, 음성 폴더, 결과, 목소리 순서). 목소리 순서의 첫 번째가 영상의 기본 목소리다.
VIDEOS = {
    "how-it-works": ("docs/motion/how-it-works.src.html", "docs/motion/narration.json", "docs/motion/audio",
                     "docs/how-it-works.html", {"charon": "남성", "sulafat": "여성"}),
    "intro": ("docs/motion/intro.src.html", "docs/motion/intro.narration.json", "docs/motion/audio-intro",
              "docs/intro.html", {"charon": "남성", "sulafat": "여성"}),
}
NAME = sys.argv[1] if len(sys.argv) > 1 else "how-it-works"
if NAME not in VIDEOS:
    sys.exit(f"모르는 영상: {NAME} (가능: {', '.join(VIDEOS)})")
_s, _n, _a, _o, VOICES = VIDEOS[NAME]
SRC, NARR, AUDIO_DIR, OUT = ROOT / _s, ROOT / _n, ROOT / _a, ROOT / _o
FONT_DIRS = [Path.home() / "Library/Fonts", Path("/Library/Fonts")]
WEIGHTS = {400: "Pretendard-Regular.otf", 600: "Pretendard-SemiBold.otf", 700: "Pretendard-Bold.otf"}


def font_faces(chars: str) -> str:
    try:
        from fontTools import subset
        from fontTools.ttLib import TTFont
    except ImportError:
        print("fonttools가 없어 글꼴을 넣지 않습니다(시스템 글꼴로 표시)")
        return ""
    css = []
    for w, name in WEIGHTS.items():
        path = next((d / name for d in FONT_DIRS if (d / name).exists()), None)
        if path is None:
            print(f"글꼴 없음: {name} — 건너뜀")
            continue
        font = TTFont(path)
        opts = subset.Options()
        opts.flavor = "woff2"
        opts.layout_features = ["*"]
        sub = subset.Subsetter(opts)
        sub.populate(text=chars)
        sub.subset(font)
        buf = io.BytesIO()
        font.flavor = "woff2"
        font.save(buf)
        b64 = base64.b64encode(buf.getvalue()).decode()
        css.append(f'@font-face{{font-family:"Pretendard";font-weight:{w};font-display:swap;'
                   f'src:url(data:font/woff2;base64,{b64}) format("woff2")}}')
    return "\n".join(css)


def audio_obj() -> dict | None:
    voices = {}
    for v, label in VOICES.items():
        d = AUDIO_DIR / v
        dp = d / "durations.json"
        if not dp.exists():
            continue
        durs = json.loads(dp.read_text(encoding="utf-8"))["durations"]
        srcs = []
        for i in range(1, len(durs) + 1):
            f = d / f"scene_{i}.m4a"
            srcs.append("data:audio/mp4;base64," + base64.b64encode(f.read_bytes()).decode())
        voices[v] = {"label": label, "durs": durs, "src": srcs}
    return {"voices": voices} if voices else None


def main() -> None:
    html = SRC.read_text(encoding="utf-8")
    texts = [s["text"] for s in json.loads(NARR.read_text(encoding="utf-8"))["scenes"]]
    html = html.replace("const NARR=[];", "const NARR=" + json.dumps(texts, ensure_ascii=False) + ";", 1)
    au = audio_obj()
    if au:
        html = html.replace("const AUDIO=null;", "const AUDIO=" + json.dumps(au, ensure_ascii=False) + ";", 1)
    chars = "".join(sorted(set(html + "".join(texts) + "0123456789")))
    html = html.replace("/*FONTS*/", font_faces(chars), 1)
    OUT.write_text(html, encoding="utf-8")
    print(f"만들었습니다: {OUT} ({OUT.stat().st_size / 1e6:.1f}MB, 음성 {'있음' if au else '없음'})")


if __name__ == "__main__":
    main()
