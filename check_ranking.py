
import json
import re

from collections import defaultdict
from pathlib import Path


# ==========================================
# 기본 설정
# ==========================================

path = Path("data/ranking.json")

investors = ["외국인", "기관", "개인"]

markets = ["KOSPI", "KOSDAQ"]


# ==========================================
# 파일 확인
# ==========================================

if not path.exists():
    raise SystemExit("오류: ranking.json 파일이 없습니다.")

with path.open(encoding="utf-8") as f:
    data = json.load(f)

if not isinstance(data, list):
    raise SystemExit("오류: JSON 최상위 구조가 리스트가 아닙니다.")


# ==========================================
# 데이터 분석
# ==========================================

stocks = defaultdict(set)

investor_stocks = defaultdict(set)

duplicate_rows = []

invalid = []

unknown_investors = []

seen = {}

for i, row in enumerate(data, 1):

    if not isinstance(row, dict):
        invalid.append((i, "잘못된 행 구조"))
        continue

    code = str(row.get("code", "")).strip()

    market = str(row.get("market", "")).strip().upper()

    investor = str(row.get("investor", "")).strip()

    # 종목코드 검사
    if not re.fullmatch(r"\d{6}", code):

        invalid.append((i, f"종목코드 오류: {code}"))
        continue

    # 시장 검사
    if market not in markets:

        invalid.append((i, f"시장 오류: {market}"))
        continue

    # 투자자 검사
    if investor not in investors:

        unknown_investors.append(
            (i, investor, code)
        )
        continue

    key = (market, code)

    stocks[key].add(investor)

    investor_stocks[investor].add(key)

    # 동일 종목 + 동일 투자자 중복 검사
    duplicate_key = (market, code, investor)

    if duplicate_key in seen:

        duplicate_rows.append({
            "code": code,
            "market": market,
            "investor": investor,
            "first_row": seen[duplicate_key],
            "duplicate_row": i
        })

    else:

        seen[duplicate_key] = i


# ==========================================
# 결과 출력
# ==========================================

print("=" * 60)
print("RANKING.JSON 정밀 검증")
print("=" * 60)

print()

print("전체 행:", len(data))

print("고유 종목:", len(stocks))

print()

print("[투자자별 고유 종목 수]")

for investor in investors:

    print(
        f"{investor}: "
        f"{len(investor_stocks[investor])}개"
    )

print()

print("[시장별 고유 종목 수]")

for market in markets:

    count = sum(
        1
        for m, code in stocks
        if m == market
    )

    print(f"{market}: {count}개")

print()

print("[투자자별 중복 행]")

print("중복:", len(duplicate_rows))

for item in duplicate_rows[:20]:

    print(item)

print()

print("[투자자 정보 오류]")

print("오류:", len(unknown_investors))

for item in unknown_investors[:20]:

    print(item)

print()

print("[잘못된 데이터]")

print("오류:", len(invalid))

for item in invalid[:20]:

    print(item)

print()

# ==========================================
# 추가 통계
# ==========================================

print("[투자자 매칭 통계]")

for count in (1, 2, 3):

    matched = sum(
        1
        for names in stocks.values()
        if len(names) == count
    )

    print(
        f"{count}개 투자자 데이터 존재: "
        f"{matched}개 종목"
    )

print()

# ==========================================
# 최종 판정
# ==========================================

print("=" * 60)

if invalid or unknown_investors or duplicate_rows:

    print("검증 결과: FAIL")

    raise SystemExit(1)

else:

    print("검증 결과: PASS")

    print("전체 행과 고유 종목 구분 확인 완료")

    print("투자자별 데이터 확인 완료")

    print("중복 및 오류 없음")

print("=" * 60)
