"""합성 자유 서술 문서 생성기: docx·hwpx·txt·pdf (실제 데이터 금지).

명부(make_fake_roster)의 합성 인물 일부와, 명부에 없는 새 이름을 섞는다.
새 이름은 검토 화면에서 사람이 추가해야 가려진다(검토 후 공개 테스트용).
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import docx

NEW_NAME = "남궁하람"  # 명부에 없는 합성 이름(4글자, 성 추정 규칙에도 안 걸림)


def write_docx(path: Path, people) -> None:
    d = docx.Document()
    d.add_heading("인사위원회 회의록", level=1)
    d.add_paragraph(f"참석: {people[0].name}, {people[1].name}, {NEW_NAME}")
    d.add_paragraph(f"{people[0].name} 과장의 연락처 {people[0].phone}로 결과 통보")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "대상자", "주민등록번호"
    t.cell(1, 0).text, t.cell(1, 1).text = people[2].name, people[2].rrn
    d.core_properties.author = people[3].name  # 문서 속성 속 이름(나가면 안 됨)
    d.sections[0].header.paragraphs[0].text = f"작성 {people[6].name}"  # 숨은 자리: 머리글
    d.sections[0].footer.paragraphs[0].text = f"문의 {people[6].phone}"  # 숨은 자리: 바닥글
    d.save(path)


_HWPX_NS = ('xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
            'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"')


def _p(text: str) -> str:
    return f'<hp:p><hp:run><hp:t>{text}</hp:t></hp:run></hp:p>'


def write_hwpx(path: Path, people) -> None:
    table = ('<hp:p><hp:run><hp:tbl><hp:tr>'
             f'<hp:tc><hp:subList>{_p("성명")}</hp:subList></hp:tc>'
             f'<hp:tc><hp:subList>{_p(people[4].name)}</hp:subList></hp:tc>'
             '</hp:tr></hp:tbl></hp:run></hp:p>')
    sec = (f'<?xml version="1.0" encoding="UTF-8"?><hs:sec {_HWPX_NS}>'
           + _p("출장 결과 보고") + _p(f"출장자 {people[4].name}, 동행 {NEW_NAME}")
           + _p(f"정산 계좌 {people[4].account}") + table
           + ('<hp:p><hp:run><hp:t>본문</hp:t><hp:ctrl><hp:footNote><hp:subList>'
              f'{_p("각주: " + people[7].name + " 확인")}</hp:subList></hp:footNote></hp:ctrl></hp:run></hp:p>')
           + '</hs:sec>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/hwp+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("Contents/section0.xml", sec)
        z.writestr("Contents/content.hpf", "<opf/>")


def write_txt(path: Path, people) -> None:
    path.write_text(f"메모\n{people[5].name} 선생님 휴대폰 {people[5].phone}\n이메일 test.user@example.ac.kr\n", encoding="utf-8")


def write_pdf(path: Path) -> None:
    """ASCII 본문의 최소 PDF(한글 글꼴 없이 추출 테스트용)."""
    text = "Contact 010-4321-8765 for the report"
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, o in enumerate(objs, start=1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offs:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    path.write_bytes(bytes(out))


def generate(out: Path, people) -> dict:
    d = out / "문서"
    d.mkdir(parents=True, exist_ok=True)
    write_docx(d / "인사위원회_회의록.docx", people)
    write_hwpx(d / "출장보고.hwpx", people)
    write_txt(d / "메모.txt", people)
    write_pdf(d / "report.pdf")
    return {"dir": d, "new_name": NEW_NAME}
