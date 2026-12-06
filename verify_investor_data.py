
import os
import json
import csv
import argparse
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from naver_client import get_investor_data
from analyzer import normalize_rows, INVESTOR_ALIASES


RAW_DIR = "data/raw"
OUTPUT_DIR = "data/verification"

MAX_WORKERS = 3
QUANTITY_TOLERANCE = 0.0001
AMOUNT_TOLERANCE = 1.0
PRICE_TOLERANCE = 0.01


def load_raw_data():
    """18개 구간의 기존 수집 데이터를 읽는다."""

    records = []

    for market in ("kospi", "kosdaq"):
        for shard in range(9):

            path = os.path.join(
                RAW_DIR,
                f"{market}_{shard}.json"
            )

            if not os.path.exists(path):
                print(f"[경고] 파일 없음: {path}")
                continue

            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            if not isinstance(data, list):
                raise ValueError(f"JSON 형식 오류: {path}")

            records.extend(data)

    return records


def make_key(row):
    return (
        str(row.get("market", "")).upper(),
        str(row.get("code", "")).strip().upper(),
        str(row.get("investor", "")).strip(),
        str(row.get("date", ""))[:10]
    )


def load_stock_groups(records):
    """종목별로 기존 데이터를 분류한다."""

    groups = defaultdict(list)

    for row in records:

        if not isinstance(row, dict):
            continue

        if not all(
            row.get(key) is not None
            for key in ("market", "code", "investor", "date")
        ):
            continue

        key = (
            str(row["market"]).upper(),
            str(row["code"]).strip().upper()
        )

        groups[key].append(row)

    return groups


def fetch_fresh_data(stock_key, rows):
    """네이버 API에서 종목 데이터를 다시 가져온다."""

    market, code = stock_key
    name = str(rows[0].get("name", code))

    payload = get_investor_data(
        code,
        timeout=15,
        retries=2
    )

    fresh_rows = normalize_rows(
        payload,
        code,
        name,
        market
    )

    return fresh_rows


def number(value):
    try:
        result = float(value)

        if result != result:
            return None

        return result

    except (TypeError, ValueError):
        return None


def compare_value(old, new, tolerance):
    old_value = number(old)
    new_value = number(new)

    if old_value is None or new_value is None:
        return False

    return abs(old_value - new_value) <= tolerance


def verify_stock(stock_key, old_rows):
    """기존 데이터와 새 API 데이터를 비교한다."""

    market, code = stock_key

    try:
        fresh_rows = fetch_fresh_data(
            stock_key,
            old_rows
        )

    except Exception as e:
        return {
            "code": code,
            "market": market,
            "error": str(e),
            "details": []
        }

    old_map = {}
    duplicate_count = 0

    for row in old_rows:

        key = make_key(row)

        if key in old_map:
            duplicate_count += 1

        old_map[key] = row

    fresh_map = {}

    for row in fresh_rows:
        key = make_key(row)
        fresh_map[key] = row

    dates = {
        str(row["date"])[:10]
        for row in old_rows
    }

    investors = set(INVESTOR_ALIASES.keys())

    details = []

    for traded_date in sorted(dates):

        for investor in sorted(investors):

            key = (
                market,
                code,
                investor,
                traded_date
            )

            old = old_map.get(key)
            fresh = fresh_map.get(key)

            if old is None and fresh is None:
                continue

            if old is None:
                details.append({
                    "market": market,
                    "code": code,
                    "investor": investor,
                    "date": traded_date,
                    "status": "RAW_MISSING",
                    "old_quantity": None,
                    "new_quantity": fresh.get("net_quantity"),
                    "old_amount": None,
                    "new_amount": fresh.get("net_amount")
                })
                continue

            if fresh is None:
                details.append({
                    "market": market,
                    "code": code,
                    "investor": investor,
                    "date": traded_date,
                    "status": "API_MISSING",
                    "old_quantity": old.get("net_quantity"),
                    "new_quantity": None,
                    "old_amount": old.get("net_amount"),
                    "new_amount": None
                })
                continue

            quantity_ok = compare_value(
                old.get("net_quantity"),
                fresh.get("net_quantity"),
                QUANTITY_TOLERANCE
            )

            price_ok = compare_value(
                old.get("close"),
                fresh.get("close"),
                PRICE_TOLERANCE
            )

            amount_ok = compare_value(
                old.get("net_amount"),
                fresh.get("net_amount"),
                AMOUNT_TOLERANCE
            )

            old_quantity = number(
                old.get("net_quantity")
            )

            old_close = number(
                old.get("close")
            )

            old_amount = number(
                old.get("net_amount")
            )

            formula_ok = (
                old_quantity is not None
                and old_close is not None
                and old_amount is not None
                and abs(
                    old_amount - old_quantity * old_close
                ) <= AMOUNT_TOLERANCE
            )

            if (
                quantity_ok
                and price_ok
                and amount_ok
                and formula_ok
            ):
                status = "MATCH"

            else:
                status = "MISMATCH"

            details.append({
                "market": market,
                "code": code,
                "investor": investor,
                "date": traded_date,
                "status": status,
                "quantity_ok": quantity_ok,
                "price_ok": price_ok,
                "amount_ok": amount_ok,
                "formula_ok": formula_ok,
                "old_quantity": old.get("net_quantity"),
                "new_quantity": fresh.get("net_quantity"),
                "old_close": old.get("close"),
                "new_close": fresh.get("close"),
                "old_amount": old.get("net_amount"),
                "new_amount": fresh.get("net_amount")
            })

    return {
        "code": code,
        "market": market,
        "error": None,
        "duplicate_count": duplicate_count,
        "details": details
    }


def main():

    parser = argparse.ArgumentParser(
        description="투자자 순매수 데이터 정확성 검증"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=30,
        help="검증할 종목 수 (기본 30개)"
    )

    parser.add_argument(
        "--all",
        action="store_true",
        help="전체 종목 검증"
    )

    args = parser.parse_args()

    os.makedirs(
        OUTPUT_DIR,
        exist_ok=True
    )

    started = datetime.now(
        ZoneInfo("Asia/Seoul")
    )

    print("=" * 50)
    print("투자자 데이터 정확성 검증")
    print("=" * 50)

    records = load_raw_data()

    if not records:
        raise RuntimeError("검증할 원본 데이터가 없습니다.")

    groups = load_stock_groups(records)

    stocks = sorted(groups.keys())

    if not args.all:
        stocks = stocks[:max(1, args.limit)]

    print(f"기존 데이터 행: {len(records):,}")
    print(f"검증 대상 종목: {len(stocks):,}")
    print(f"동시 API 요청: {MAX_WORKERS}")

    results = []

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

        futures = {
            executor.submit(
                verify_stock,
                stock_key,
                groups[stock_key]
            ): stock_key
            for stock_key in stocks
        }

        for index, future in enumerate(
            as_completed(futures),
            start=1
        ):

            stock_key = futures[future]

            try:
                result = future.result()

            except Exception as e:
                result = {
                    "code": stock_key[1],
                    "market": stock_key[0],
                    "error": str(e),
                    "details": []
                }

            results.append(result)

            if index % 20 == 0 or index == len(stocks):
                print(
                    f"진행 {index}/{len(stocks)} "
                    f"| 종목 {stock_key[1]}",
                    flush=True
                )

    all_details = []

    api_errors = []
    duplicates = 0

    for result in results:

        if result.get("error"):
            api_errors.append(result)
            continue

        duplicates += result.get(
            "duplicate_count", 0
        )

        all_details.extend(
            result.get("details", [])
        )

    counts = defaultdict(int)

    for row in all_details:
        counts[row["status"]] += 1

    matched = counts["MATCH"]
    mismatched = counts["MISMATCH"]
    raw_missing = counts["RAW_MISSING"]
    api_missing = counts["API_MISSING"]

    completed_stocks = len(stocks) - len(api_errors)

    finished = datetime.now(
        ZoneInfo("Asia/Seoul")
    )

    timestamp = finished.strftime(
        "%Y%m%d_%H%M%S"
    )

    # 불일치 CSV 저장

    csv_path = os.path.join(
        OUTPUT_DIR,
        f"investor_mismatches_{timestamp}.csv"
    )

    mismatch_rows = [
        row for row in all_details
        if row["status"] != "MATCH"
    ]

    if mismatch_rows:

        fields = sorted({
            key
            for row in mismatch_rows
            for key in row
        })

        with open(
            csv_path,
            "w",
            encoding="utf-8-sig",
            newline=""
        ) as f:

            writer = csv.DictWriter(
                f,
                fieldnames=fields
            )

            writer.writeheader()
            writer.writerows(mismatch_rows)

    # 전체 요약 저장

    summary = {
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "total_raw_rows": len(records),
        "target_stocks": len(stocks),
        "completed_stocks": completed_stocks,
        "api_errors": len(api_errors),
        "compared_records": len(all_details),
        "matched": matched,
        "mismatched": mismatched,
        "raw_missing": raw_missing,
        "api_missing": api_missing,
        "duplicate_raw_rows": duplicates,
        "match_rate": (
            round(
                matched / len(all_details) * 100,
                2
            )
            if all_details else 0
        ),
        "errors": api_errors
    }

    json_path = os.path.join(
        OUTPUT_DIR,
        f"investor_verification_{timestamp}.json"
    )

    with open(
        json_path,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            summary,
            f,
            ensure_ascii=False,
            indent=2
        )

    print("\n========== 검증 결과 ==========")
    print(f"대상 종목: {len(stocks)}")
    print(f"조회 성공: {completed_stocks}")
    print(f"API 실패: {len(api_errors)}")
    print(f"비교 행: {len(all_details)}")
    print(f"일치: {matched}")
    print(f"불일치: {mismatched}")
    print(f"기존 데이터 누락: {raw_missing}")
    print(f"API 데이터 누락: {api_missing}")
    print(f"기존 중복 행: {duplicates}")
    print(f"일치율: {summary['match_rate']}%")

    print("\n결과 저장:")
    print(json_path)

    if mismatch_rows:
        print(csv_path)

    print("\n검증 완료")


if __name__ == "__main__":
    main()

