"""합성 사대보험 명부·급여 대장 생성기 (실제 데이터 금지).

- 이름: 흔한 성 + 무작위 2음절
- 주민번호: 형식·생년월일은 맞지만 체크섬은 일부러 틀리게(실존 번호와 겹치지 않게)
- 비고란 일부에 자유 서술·전화번호·주민번호를 섞는다(탐지 테스트용)
- 급여 대장에는 명부의 같은 인물 일부를 넣는다(토큰 일관성 테스트용)

사용: uv run python fixtures/make_fake_roster.py <출력폴더> [--seed 7]
"""

from __future__ import annotations

import argparse
import csv
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import openpyxl

SURNAMES = "김이박최정강조윤장임한오서신권황안송류홍"
SYLLABLES = "민서준지현우예진수연도윤하은재영성호경태아린채율시훈혜선미정"
DEPTS = ["공과대학", "인문대학", "자연과학대학", "경영대학", "학생처", "총무처", "기획처"]
RANKS = ["직원", "주임", "대리", "과장", "팀장"]
DISEASES = ["허리디스크", "고혈압", "골절", "독감"]

W = [2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5]


def fake_rrn(rng: random.Random, birth: date, male: bool) -> str:
    """형식은 맞지만 체크섬이 틀린 주민번호."""
    g = (1 if male else 2) if birth.year < 2000 else (3 if male else 4)
    body = f"{birth:%y%m%d}{g}" + "".join(str(rng.randint(0, 9)) for _ in range(5))
    good = (11 - sum(int(body[i]) * W[i] for i in range(12)) % 11) % 10
    bad = (good + rng.randint(1, 9)) % 10
    return f"{body[:6]}-{body[6:]}{bad}"


@dataclass
class Person:
    name: str
    rrn: str
    phone: str
    account: str
    dept: str
    rank: str
    hired: date
    salary: int
    note: str
    disease: str | None


def make_people(n: int, seed: int) -> list[Person]:
    rng = random.Random(seed)
    names: set[str] = set()
    people = []
    while len(people) < n:
        name = rng.choice(SURNAMES) + rng.choice(SYLLABLES) + rng.choice(SYLLABLES)
        if name in names:
            continue
        names.add(name)
        birth = date(1965, 1, 1) + timedelta(days=rng.randint(0, 365 * 38))
        male = rng.random() < 0.5
        rrn = fake_rrn(rng, birth, male)
        phone = f"010-{rng.randint(2000, 9999)}-{rng.randint(1000, 9999)}"
        account = f"{rng.randint(100, 999)}-{rng.randint(10, 99)}-{rng.randint(100000, 999999)}"
        r = rng.random()
        if r < 0.15:
            note = f"{name[0]}○○ 선생 병가"
        elif r < 0.25:
            note = f"연락처 {phone} 로 변경 요청"
        elif r < 0.30:
            note = f"정정 전 번호 {rrn}"
        elif r < 0.35:
            note = f"{name} 본인 확인 완료"
        else:
            note = ""
        people.append(Person(
            name=name, rrn=rrn, phone=phone, account=account,
            dept=rng.choice(DEPTS), rank=rng.choice(RANKS),
            hired=date(2000, 1, 1) + timedelta(days=rng.randint(0, 365 * 25)),
            salary=rng.randrange(2_500_000, 7_500_000, 10_000) + rng.randint(0, 9) * 1000,
            note=note, disease=rng.choice(DISEASES) if rng.random() < 0.2 else None,
        ))
    return people


ROSTER_HEADERS = ["성명", "주민등록번호", "연락처", "계좌번호", "부서", "직급", "입사일", "보수월액", "병명", "비고"]


def write_roster(people: list[Person], path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "명부"
    ws.append(ROSTER_HEADERS)
    for p in people:
        ws.append([p.name, p.rrn, p.phone, p.account, p.dept, p.rank, p.hired, p.salary, p.disease, p.note or None])
    for row in ws.iter_rows(min_row=2, min_col=7, max_col=7):
        for c in row:
            c.number_format = "yyyy-mm-dd"
    from openpyxl.comments import Comment
    ws["F3"].comment = Comment(f"{people[0].name} 팀장 확인 필요, {people[0].phone}", people[1].name)
    ws["I4"].comment = Comment("진단서 제출", people[1].name)  # 차단 열(병명) 메모 → 내용째 숨김
    ws2 = wb.create_sheet(people[0].name + "_메모")  # 시트명 속 이름 테스트
    ws2.append(["항목", "내용"])
    ws2.append(["담당", people[0].name])
    wb.properties.creator = people[1].name  # 문서 속성 속 이름(응답에 나가면 안 됨)
    wb.save(path)


def write_payroll(people: list[Person], path: Path, seed: int) -> list[Person]:
    rng = random.Random(seed + 1)
    subset = rng.sample(people, 20)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "2026-11"
    ws.append(["이름", "주민번호", "부서", "기본급", "수당", "합계"])
    for i, p in enumerate(subset, start=2):
        allowance = rng.randrange(100_000, 800_000, 10_000)
        ws.append([p.name, p.rrn.replace("-", ""), p.dept, p.salary, allowance, f"=D{i}+E{i}"])
    wb.save(path)
    return subset


def write_csv(people: list[Person], path: Path) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["성명", "주민등록번호", "휴대폰", "직급", "메모"])
        for p in people[:10]:
            w.writerow([p.name, p.rrn, p.phone, p.rank, p.note])


def generate(out: Path, seed: int = 7) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    people = make_people(50, seed)
    write_roster(people, out / "사대보험_명부.xlsx")
    subset = write_payroll(people, out / "급여대장_2026-11.xlsx", seed)
    write_csv(people, out / f"{people[2].name}_개인정보.csv")  # 파일명 속 이름 테스트
    return {"people": people, "payroll": subset}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    generate(Path(a.out), a.seed)
    print(f"합성 데이터 생성: {a.out}")
