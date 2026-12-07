
import json
import csv
import argparse

from pathlib import Path
from collections import defaultdict
from datetime import datetime


# ==========================================
# 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

MERGED_FILE = BASE_DIR / "data" / "merged.json"
OUTPUT_DIR = BASE_DIR / "data" / "verification"

INVESTOR_ORDER = [
    "개인",
    "외국인",
    "기관",
    "금융투자",
    "보험",
    "투신",
    "사모",
    "은행",
    "기타금융",
    "연기금",
    "기타법인",
    "기타외국인"
]


# ==========================================
# 종목코드 정규화
# ==========================================

def normalize_code(value):

    if value is None:
        return None

    code = str(value).strip()

    if code.endswith(".0"):
        code = code[:-2]

    if code.isdigit():
        code = code.zfill(6)

    return code


# ==========================================
# JSON 로드
# ==========================================

def load_merged():

    if not MERGED_FILE.exists():

        raise FileNotFoundError(
            f"파일을 찾을 수 없습니다: {MERGED_FILE}"
        )

    print("merged.json 읽는 중...")

    with open(
        MERGED_FILE,
        "r",
        encoding="utf-8"
    ) as f:

        data = json.load(f)

    if not isinstance(data, list):

        raise ValueError(
            "merged.json 최상위 구조는 배열이어야 합니다."
        )

    print(f"전체 레코드: {len(data):,}개")

    return data


# ==========================================
# 종목 데이터 추출
# ==========================================

def extract_stock(records, target_code):

    target_code = normalize_code(target_code)

    selected = []

    for row in records:

        if not isinstance(row, dict):
            continue

        code = normalize_code(
            row.get("code")
        )

        if code == target_code:
            selected.append(row)

    return selected


# ==========================================
# 데이터 정렬
# ==========================================

def sort_records(records):

    investor_order = {
        name: index
        for index, name in enumerate(INVESTOR_ORDER)
    }

    return sorted(
        records,
        key=lambda row: (
            str(row.get("date", "")),
            investor_order.get(
                row.get("investor", ""),
                999
            ),
            str(row.get("investor", ""))
        )
    )


# ==========================================
# 날짜별 투자자 데이터 그룹화
# ==========================================

def group_by_date(records):

    grouped = defaultdict(list)

    for row in records:

        grouped[
            str(row.get("date", ""))[:10]
        ].append(row)

    result = {}

    for date in sorted(grouped):

        result[date] = sort_records(
            grouped[date]
        )

    return result


# ==========================================
# 투자자별 요약
# ==========================================

def investor_summary(records):

    summary = defaultdict(
        lambda: {
            "record_count": 0,
            "net_quantity_sum": 0,
            "net_amount_sum": 0
        }
    )

    for row in records:

        investor = row.get(
            "investor",
            "미분류"
        )

        item = summary[investor]

        item["record_count"] += 1

        try:
            item["net_quantity_sum"] += float(
                row.get("net_quantity") or 0
            )
        except (ValueError, TypeError):
            pass

        try:
            item["net_amount_sum"] += float(
                row.get("net_amount") or 0
            )
        except (ValueError, TypeError):
            pass

    return dict(summary)


# ==========================================
# JSON 저장
# ==========================================

def save_json(path, data):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temp = path.with_suffix(".tmp")

    with open(
        temp,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )

    temp.replace(path)


# ==========================================
# CSV 저장
# ==========================================

def save_csv(path, records):

    if not records:
        return

    fields = [
        "date",
        "code",
        "name",
        "market",
        "investor",
        "net_quantity",
        "close",
        "change",
        "change_rate",
        "net_amount"
    ]

    with open(
        path,
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=fields,
            extrasaction="ignore"
        )

        writer.writeheader()

        writer.writerows(records)


# ==========================================
# 메인
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description="merged.json 종목별 데이터 추출"
    )

    parser.add_argument(
        "--code",
        required=True,
        help="추출할 종목코드"
    )

    args = parser.parse_args()

    code = normalize_code(args.code)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    print("=" * 55)
    print("MERGED 종목별 데이터 추출")
    print("=" * 55)

    records = load_merged()

    selected = extract_stock(
        records,
        code
    )

    if not selected:

        print(f"\n종목코드 {code} 데이터가 없습니다.")
        return

    selected = sort_records(selected)

    first = selected[0]

    name = first.get("name", code)
    market = first.get("market", "")

    dates = sorted({
        str(row.get("date", ""))[:10]
        for row in selected
    })

    grouped = group_by_date(selected)

    summary = investor_summary(selected)

    # ======================================
    # JSON 결과
    # ======================================

    output = {

        "created_at": datetime.now().isoformat(),

        "code": code,

        "name": name,

        "market": market,

        "total_records": len(selected),

        "total_dates": len(dates),

        "date_range": {
            "start": dates[0],
            "end": dates[-1]
        },

        "investor_summary": summary,

        "records": selected,

        "grouped_by_date": grouped

    }

    json_path = (
        OUTPUT_DIR / f"{code}.json"
    )

    csv_path = (
        OUTPUT_DIR / f"{code}.csv"
    )

    save_json(
        json_path,
        output
    )

    save_csv(
        csv_path,
        selected
    )

    # ======================================
    # 출력
    # ======================================

    print("\n========== 추출 결과 ==========")

    print("종목명:", name)
    print("종목코드:", code)
    print("시장:", market)

    print("전체 레코드:", len(selected))
    print("거래 날짜:", len(dates))

    print(
        "기간:",
        dates[0],
        "~",
        dates[-1]
    )

    print("\n투자자별 레코드:")

    for investor, data in summary.items():

        print(
            f"{investor}: "
            f"{data['record_count']}건 "
            f"| 순매수 수량 합계 "
            f"{data['net_quantity_sum']:,.0f} "
            f"| 순매수 금액 합계 "
            f"{data['net_amount_sum']:,.0f}"
        )

    print("\n저장 완료:")
    print(json_path)
    print(csv_path)

    print("\n추출 완료")


if __name__ == "__main__":
    main()

