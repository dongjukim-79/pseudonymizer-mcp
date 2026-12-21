"""로컬 전용 OCR: macOS Apple Vision(온디바이스) + pypdfium2(PDF 페이지 렌더링).

- 원문이 밖으로 나가지 않는다(클라우드 OCR 금지). 렌더링한 페이지 이미지는 디스크에 쓰지 않고 메모리로 넘긴다.
- Accurate 모드 고정(Fast 모드는 한국어 미지원), 언어 보정 끔(번호를 바꾸지 않게).
- OCR이 흔히 헷갈리는 글자(O↔0, l·I·|↔1)는 숫자 사이에서만 숫자로 바로잡는다 → 오인식된 주민·전화번호도 탐지되게.
- 결과는 (경로, 수정 시각, 크기) 기준으로 메모리에 캐시한다.
"""

from __future__ import annotations

import io
import re
import sys
from functools import lru_cache
from pathlib import Path

IMAGE_FORMATS = {".png", ".jpg", ".jpeg", ".heic", ".tif", ".tiff"}
_CONFUSE = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1"})
_NEAR_DIGIT = re.compile(r"(?<=[\d\-])[OolI|]|[OolI|](?=[\d\-]{2})")


def normalize_digits(text: str) -> str:
    # 연달아 헷갈린 글자(9OO1…)도 고치도록 바뀌지 않을 때까지 반복
    for _ in range(20):
        new = _NEAR_DIGIT.sub(lambda m: m.group(0).translate(_CONFUSE), text)
        if new == text:
            return new
        text = new
    return text


def _vision():
    if sys.platform != "darwin":
        return None
    try:
        import Vision  # pyobjc-framework-Vision
        from Foundation import NSData
    except ImportError:
        return None
    return Vision, NSData


def _request(Vision, langs):
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    req.setRecognitionLanguages_(list(langs))
    req.setUsesLanguageCorrection_(False)
    return req


@lru_cache(maxsize=1)
def available() -> bool:
    v = _vision()
    if v is None:
        return False
    try:
        langs, _ = _request(v[0], ("ko-KR",)).supportedRecognitionLanguagesAndReturnError_(None)
        return "ko-KR" in (langs or [])
    except Exception:
        return False


def ocr_bytes(data: bytes, langs=("ko-KR", "en-US")) -> list[tuple[str, float]]:
    """이미지 바이트 → [(줄 텍스트, 신뢰도)] 위→아래, 왼→오른 순."""
    v = _vision()
    if v is None or not available():
        raise RuntimeError("이 PC에서는 한국어 OCR을 쓸 수 없습니다(macOS Vision 필요)")
    Vision, NSData = v
    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(NSData.dataWithBytes_length_(data, len(data)), None)
    req = _request(Vision, langs)
    ok, err = handler.performRequests_error_([req], None)
    if not ok:
        raise RuntimeError("OCR 실패")
    rows = []
    for obs in req.results() or []:
        cands = obs.topCandidates_(1)
        if not cands:
            continue
        bb = obs.boundingBox()
        y_top = 1.0 - bb.origin.y - bb.size.height
        rows.append((round(y_top, 2), bb.origin.x, normalize_digits(str(cands[0].string())), float(cands[0].confidence())))
    rows.sort()
    return [(t, c) for _, _, t, c in rows]


def _key(path: Path):
    st = Path(path).stat()
    return (str(path), st.st_mtime_ns, st.st_size)


@lru_cache(maxsize=64)
def _ocr_image_cached(key) -> tuple:
    return tuple(ocr_bytes(Path(key[0]).read_bytes()))


def ocr_image(path: Path) -> list[tuple[str, float]]:
    return list(_ocr_image_cached(_key(path)))


@lru_cache(maxsize=32)
def _ocr_pdf_cached(key, pages: tuple) -> dict:
    import pypdfium2 as pdfium

    out = {}
    pdf = pdfium.PdfDocument(key[0])
    try:
        for i in pages:
            page = pdf[i]
            buf = io.BytesIO()
            page.render(scale=300 / 72).to_pil().save(buf, format="PNG")
            out[i] = tuple(ocr_bytes(buf.getvalue()))
            page.close()
    finally:
        pdf.close()
    return out


def ocr_pdf_pages(path: Path, pages: list[int]) -> dict[int, list[tuple[str, float]]]:
    """텍스트 레이어가 없는 페이지(0부터) 번호 목록 → {페이지: 줄 목록}."""
    if not pages:
        return {}
    return {k: list(v) for k, v in _ocr_pdf_cached(_key(path), tuple(pages)).items()}
