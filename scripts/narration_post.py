"""나레이션 후처리: narrate.py가 받은 wav(ffmpeg 없는 PC) → 앞뒤 무음 자르기 → m4a(AAC 48kbps, macOS afconvert).

사용: python3 scripts/narration_post.py <raw 폴더> [--voices sulafat,charon] [--narr 대본.json --out 음성폴더]
      raw 폴더: <목소리>/scene_<n>.wav (narrate.py) 또는 <목소리>_<n>.wav (DGX·3090 tts_batch.py) 둘 다 받는다
결과: docs/motion/audio/<목소리>/scene_<n>.m4a + durations.json (소개 영상: --narr docs/motion/intro.narration.json --out docs/motion/audio-intro)
점검: 장면 길이가 say 글자 수 × 0.085초보다 짧으면 끝이 잘린 것으로 보고 알린다(그 장면만 --only로 다시 만든다).
"""

from __future__ import annotations

import argparse
import array
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/motion/audio"
NARR = ROOT / "docs/motion/narration.json"
THRESH_DB = -50.0


def trim(src: Path, dst: Path) -> float:
    with wave.open(str(src)) as w:
        ch, sw, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw != 2:
        raise SystemExit(f"16비트 wav만 처리합니다: {src}")
    a = array.array("h", raw)
    lim = 32768 * 10 ** (THRESH_DB / 20)
    frames = len(a) // ch
    amp = [max(abs(a[i * ch + c]) for c in range(ch)) for i in range(frames)]
    start = next((i for i, v in enumerate(amp) if v > lim), 0)
    end = next((i for i in range(frames - 1, -1, -1) if amp[i] > lim), frames - 1) + 1
    pad = int(rate * 0.05)  # 50ms 여유
    start, end = max(0, start - pad), min(frames, end + pad)
    with wave.open(str(dst), "wb") as o:
        o.setnchannels(ch)
        o.setsampwidth(sw)
        o.setframerate(rate)
        o.writeframes(a[start * ch:end * ch].tobytes())
    return (end - start) / rate


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", type=Path)
    ap.add_argument("--voices", default="sulafat,charon")
    ap.add_argument("--narr", type=Path, default=NARR)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    says = [(s.get("say") or s["text"]) for s in json.loads(a.narr.read_text(encoding="utf-8"))["scenes"]]
    bad = []
    for v in [x.strip() for x in a.voices.split(",") if x.strip()]:
        d = a.out / v
        d.mkdir(parents=True, exist_ok=True)
        durs = []
        for i in range(1, len(says) + 1):
            src = a.raw / v / f"scene_{i}.wav"
            if not src.exists():
                src = a.raw / f"{v}_{i}.wav"  # tts_batch.py 형식
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td) / "t.wav"
                sec = trim(src, tmp)
                subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", "48000", "-c", "1", str(tmp), str(d / f"scene_{i}.m4a")],
                               check=True)
            durs.append(round(sec, 3))
            need = len(says[i - 1]) * 0.085
            flag = "  ← 잘렸을 수 있음" if sec < need else ""
            if flag:
                bad.append((v, i))
            print(f"{v} 장면 {i:2d}: {sec:5.1f}초 (최소 {need:4.1f}초){flag}")
        (d / "durations.json").write_text(json.dumps({"voice": v, "durations": durs}, ensure_ascii=False), encoding="utf-8")
    if bad:
        print("다시 만들 장면:", bad)
        return 1
    print("완료:", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
