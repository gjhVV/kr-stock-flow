
import json
from collections import defaultdict
from pathlib import Path

# ==========================================
# 설정
# ==========================================

FILE = Path("data/ranking.json")

INVESTORS = ["외국인", "기관", "개인"]

# ==========================================
# 데이터 로드
# ==========================================

if not FILE.exists():
    raise SystemExit("ranking.json 파일이 없습니다.")

with FILE.open(encoding="utf-8") as f:
    data = json.load(f)

if not isinstance(data, list):
    raise SystemExit("JSON 구조 오류")

# ==========================================
# 종목별 투자자 순매수 집계
# ==========================================

stocks = defaultdict(dict)

invalid = []

for index, row in enumerate(data, 1):

    if not isinstance(row, dict):
        invalid.append((index, "잘못된 행"))
        continue

    code = str(row.get("code", "")).strip()
    market = str(row.get("market", "")).strip().upper()
    investor = str(row.get("investor", "")).strip()

    if not code or market not in ("KOSPI", "KOSDAQ"):
        invalid.append((index, "종목코드 또는 시장 오류"))
        continue

    if investor not in INVESTORS:
        invalid.append((index, "투자자 오류"))
        continue

    raw_quantity = row.get("net_quantity")

    try:
        net_quantity = float(
            str(raw_quantity).replace(",", "").strip()
        )
    except (ValueError, TypeError):
        invalid.append((index, "순매수 수량 오류"))
        continue

    if not isinstance(net_quantity, (int, float)):
        invalid.append((index, "순매수 수량 형식 오류"))
        continue

    key = (market, code)

    stocks[key][investor] = net_quantity

# ==========================================
# 순매수 종목 분류
# ==========================================

match_counts = {
    0: [],
    1: [],
    2: [],
    3: []
}

triple_buying = []

investor_buying = {
    investor: set()
    for investor in INVESTORS
}

for key, values in stocks.items():

    matched = [
        investor
        for investor in INVESTORS
        if values.get(investor, 0) > 0
    ]

    match_counts[len(matched)].append(key)

    for investor in matched:
        investor_buying[investor].add(key)

    if len(matched) == 3:
        triple_buying.append({
            "market": key[0],
            "code": key[1],
            "quantities": {
                investor: values[investor]
                for investor in INVESTORS
            }
        })

# ==========================================
# 결과 출력
# ==========================================

print("=" * 60)
print("외국인 · 기관 · 개인 동시 순매수 검증")
print("=" * 60)

print("전체 고유 종목:", len(stocks))

print("\n[투자자별 순매수 종목]")

for investor in INVESTORS:
    print(
        f"{investor}: "
        f"{len(investor_buying[investor])}개"
    )

print("\n[순매수 투자자 수별 종목]")

for count in range(4):
    print(
        f"{count}개 투자자 순매수: "
        f"{len(match_counts[count])}개"
    )

print("\n[3개 투자자 동시 순매수 종목]")

print("동시 순매수:", len(triple_buying), "개")

for item in triple_buying:
    print(
        item["market"],
        item["code"],
        item["quantities"]
    )

print("\n[데이터 오류]")
print("오류:", len(invalid))

for item in invalid[:20]:
    print(item)

print("\n" + "=" * 60)

if invalid:
    print("검증 결과: FAIL")
    raise SystemExit(1)

print("검증 결과: PASS")
print("순매수 기준 분석 완료")

print("=" * 60)

