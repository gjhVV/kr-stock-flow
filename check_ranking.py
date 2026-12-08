
import json
from collections import defaultdict
from pathlib import Path

path = Path("data/ranking.json")

with path.open(encoding="utf-8") as f:
    data = json.load(f)

investors = ["외국인", "기관", "개인"]

# 시장 + 종목코드 기준 그룹화
stocks = defaultdict(set)
investor_stocks = defaultdict(set)
invalid = []

for i, row in enumerate(data, 1):
    if not isinstance(row, dict):
        invalid.append((i, "잘못된 행"))
        continue

    code = str(row.get("code", "")).strip()

    market = str(row.get("market", "")).upper()
    investor = row.get("investor")

    if not code or market not in ("KOSPI", "KOSDAQ"):
        invalid.append((i, "종목코드 또는 시장 오류"))
        continue

    key = (market, code)

    stocks[key].add(investor)

    if investor in investors:
        investor_stocks[investor].add(key)

print("=" * 50)
print("랭킹 데이터 검증")
print("=" * 50)

print("전체 행:", len(data))
print("고유 종목:", len(stocks))

for investor in investors:
    print(
        f"{investor}: "
        f"{len(investor_stocks[investor])}개"
    )

print("\n시장별 종목 수")

for market in ("KOSPI", "KOSDAQ"):
    count = sum(
        1 for m, code in stocks if m == market
    )
    print(f"{market}: {count}개")

print("\n투자자별 중복 행")

for key, names in stocks.items():
    if len(names) > 1:
        print(key, sorted(str(x) for x in names))

print("\n잘못된 행:", len(invalid))

for item in invalid[:20]:
    print(item)

print("\n검증 완료")

