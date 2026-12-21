"""로컬 OCR: 합성 이미지·스캔 PDF(텍스트 레이어 없음). macOS Vision이 없으면 건너뛴다."""

import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from pseudonymizer.handlers import ocr

pytestmark = pytest.mark.skipif(not ocr.available(), reason="macOS Vision 한국어 OCR 없음")
FONT = "/System/Library/Fonts/AppleSDGothicNeo.ttc"


def draw(lines: list[str]) -> Image.Image:
    img = Image.new("RGB", (1400, 120 + 90 * len(lines)), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 52)
    for i, line in enumerate(lines):
        d.text((60, 60 + 90 * i), line, fill="black", font=f)
    return img


def test_normalize_digits():
    assert ocr.normalize_digits("9OO1O1-1234567") == "900101-1234567"
    assert ocr.normalize_digits("Hello OCR 010-l234-5678") == "Hello OCR 010-1234-5678"
    assert ocr.normalize_digits("Oliver 회의") == "Oliver 회의"  # 숫자와 떨어진 글자는 그대로


def test_scanned_image_and_pdf(svc, cfg, data):
    p = data["people"]
    lines = [f"면담 대상 {p[0].name}", f"연락처 {p[0].phone}", f"주민 {p[0].rrn}"]
    draw(lines).save(cfg.root / "스캔.png")
    draw(lines).save(cfg.root / "스캔본.pdf")  # 이미지만 든 PDF(텍스트 레이어 없음)
    json.loads(svc.read_file(svc.file_id("사대보험_명부.xlsx")))  # 명부 이름을 매핑표에
    for rel in ("스캔.png", "스캔본.pdf"):
        assert json.loads(svc.list_files())["files"]
        prev = svc.review_preview(rel)
        raw = "\n".join(x["text"] for x in prev)
        assert p[0].phone in raw  # 로컬 검토 화면에는 OCR 원문
        svc.publish(rel)
        out = svc.read_file(svc.file_id(rel))
        for s in (p[0].name, p[0].phone, p[0].rrn):
            assert s not in out, (rel, s)
        assert "⟦전화_" in out and "⟦주민_" in out and "OCR" in out
    # 렌더링 이미지를 디스크에 남기지 않는다
    assert not [x for x in Path(cfg.workspace).rglob("*.png") if cfg.root not in x.parents]
