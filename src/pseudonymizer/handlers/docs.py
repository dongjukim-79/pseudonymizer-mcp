"""자유 서술 문서 읽기: docx·hwpx·pdf·txt·md → 문단 목록.

문서 속성(작성자 등)은 읽지 않는다(AI에 내보낼 일이 없으므로).
표 안 글은 표 순서대로 '표 r행 c열' 문단으로 펼친다.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
from .ocr import IMAGE_FORMATS

FORMATS = {".docx", ".hwpx", ".pdf", ".txt", ".md"} | IMAGE_FORMATS


@dataclass
class Para:
    text: str
    kind: str = "p"  # p | cell | page
    where: str = ""  # 표 위치·쪽 번호 등


@dataclass
class DocData:
    paragraphs: list[Para]
    extra: dict = field(default_factory=dict)


def _docx(path: Path) -> list[Para]:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(f"{W}body")
    out: list[Para] = []
    tcount = 0

    def ptext(p) -> str:
        parts = []
        for el in p.iter():
            if el.tag == f"{W}t" and el.text:
                parts.append(el.text)
            elif el.tag in (f"{W}tab",):
                parts.append("\t")
            elif el.tag in (f"{W}br", f"{W}cr"):
                parts.append("\n")
        return "".join(parts)

    for child in body:
        if child.tag == f"{W}p":
            out.append(Para(ptext(child)))
        elif child.tag == f"{W}tbl":
            tcount += 1
            for ri, tr in enumerate(child.iter(f"{W}tr"), start=1):
                for ci, tc in enumerate(tr.findall(f"{W}tc"), start=1):
                    t = "\n".join(ptext(p) for p in tc.iter(f"{W}p"))
                    out.append(Para(t, "cell", f"표{tcount} {ri}행 {ci}열"))
    # 숨은 자리: 머리글·바닥글·각주·미주·메모. 메모 작성자 등 속성은 읽지 않는다.
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        parts = ([(n, "머리글") for n in sorted(names) if re.fullmatch(r"word/header\d*\.xml", n)]
                 + [(n, "바닥글") for n in sorted(names) if re.fullmatch(r"word/footer\d*\.xml", n)]
                 + [(n, lbl) for n, lbl in (("word/footnotes.xml", "각주"), ("word/endnotes.xml", "미주"),
                                           ("word/comments.xml", "메모")) if n in names])
        for n, lbl in parts:
            root2 = ET.fromstring(z.read(n))
            for p in root2.iter(f"{W}p"):
                t = ptext(p)
                if t.strip():
                    out.append(Para(t, "extra", lbl))
    return out


def _top_ps(el) -> list:
    """el 아래의 hp:p 중 다른 hp:p 안에 들어 있지 않은 것."""
    found = []
    for c in el:
        if c.tag == f"{HP}p":
            found.append(c)
        elif c.tag != f"{HP}tbl":
            found.extend(_top_ps(c))
    return found


def _hwpx(path: Path) -> list[Para]:
    out: list[Para] = []
    tcount = [0]

    def walk(p, where: str) -> None:
        own, tables = [], []
        inner = []
        for run in p.findall(f"{HP}run"):
            for el in run:
                if el.tag == f"{HP}t":
                    own.append("".join(el.itertext()))
                elif el.tag == f"{HP}tbl":
                    tables.append(el)
                else:
                    # 숨은 자리: 각주·미주·머리글·바닥글·글상자·메모 같은 컨트롤 안 문단
                    inner.extend(_top_ps(el))
        text = "".join(own)
        if text or not where:
            out.append(Para(text, "cell" if where else "p", where))
        for p2 in inner:
            walk(p2, where or "주석·글상자")
        for tbl in tables:
            tcount[0] += 1
            for ri, tr in enumerate(tbl.findall(f"{HP}tr"), start=1):
                for ci, tc in enumerate(tr.findall(f"{HP}tc"), start=1):
                    for p2 in tc.iter(f"{HP}p"):
                        if p2 in tc.findall(f".//{HP}tbl//{HP}p"):
                            continue  # 표 속 표는 재귀에서 처리
                        walk(p2, f"표{tcount[0]} {ri}행 {ci}열")

    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
                       key=lambda n: int(re.search(r"\d+", n).group()))
        for n in names:
            root = ET.fromstring(z.read(n))
            for p in root.findall(f"{HP}p"):
                walk(p, "")
    return out


def _pdf(path: Path) -> list[Para]:
    """텍스트 레이어가 있으면 그대로, 없는 페이지(스캔본)는 로컬 OCR."""
    from pypdf import PdfReader

    from . import ocr

    pages = []
    for page in PdfReader(str(path)).pages:
        pages.append(page.extract_text() or "")
    scanned = [i for i, t in enumerate(pages) if not t.strip()]
    ocr_text = {}
    if scanned and ocr.available():
        ocr_text = ocr.ocr_pdf_pages(path, scanned)
    out: list[Para] = []
    for i, text in enumerate(pages):
        if i in ocr_text:
            for line, _conf in ocr_text[i]:
                out.append(Para(line, "page", f"{i + 1}쪽 OCR"))
        elif not text.strip() and scanned:
            out.append(Para("(스캔 페이지: 이 PC에서 OCR을 쓸 수 없어 내용을 읽지 못했습니다)", "page", f"{i + 1}쪽"))
        for block in re.split(r"\n\s*\n", text):
            if block.strip():
                out.append(Para(block.strip(), "page", f"{i + 1}쪽"))
    return out


def _image(path: Path) -> list[Para]:
    from . import ocr

    if not ocr.available():
        raise ValueError("이 PC에서는 이미지 OCR을 쓸 수 없습니다")
    return [Para(line, "page", "OCR") for line, _ in ocr.ocr_image(path)]


def _text(path: Path) -> list[Para]:
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("텍스트 인코딩을 알 수 없습니다")
    return [Para(b) for b in re.split(r"\r?\n", text)]


def read(path: Path) -> DocData:
    ext = Path(path).suffix.lower()
    fn = {".docx": _docx, ".hwpx": _hwpx, ".pdf": _pdf, ".txt": _text, ".md": _text}.get(ext, _image)
    return DocData(fn(Path(path)))


def summary(path: Path) -> int:
    return len(read(path).paragraphs)


# ── 새 문서 만들기 (create_file 승인 전 사본) ──
def write_new(dst: Path, fmt: str, content) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if fmt in ("md", "txt"):
        dst.write_text(str(content), encoding="utf-8")
    elif fmt == "docx":
        import docx

        d = docx.Document()
        for line in str(content).split("\n"):
            m = re.match(r"^(#{1,3})\s+(.*)$", line)
            if m:
                d.add_heading(m.group(2), level=len(m.group(1)))
            else:
                d.add_paragraph(line)
        d.core_properties.author = ""
        d.save(dst)
    elif fmt in ("csv", "xlsx"):
        rows = content
        if fmt == "csv":
            import csv

            with open(dst, "w", encoding="utf-8-sig", newline="") as fp:
                csv.writer(fp).writerows(rows)
        else:
            import openpyxl

            wb = openpyxl.Workbook()
            for r in rows:
                wb.active.append(r)
            wb.save(dst)
    else:
        raise ValueError("지원하지 않는 형식")
