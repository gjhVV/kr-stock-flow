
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


# ==========================================
# 설정
# ==========================================

RAW_DIR = "data/raw"
OUTPUT_DIR = "data/verification"

MAX_WORKERS = 3

QUANTITY_TOLERANCE = 0.0001
AMOUNT_TOLERANCE = 1.0
PRICE_TOLERANCE = 0.01


# ==========================================
# 기존 원본 데이터 로드
# ==========================================

def load_raw_data():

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

            with open(
                path,
                "r",
                encoding="utf-8"
            ) as f:

                data = json.load(f)

            if not isinstance(data, list):

                raise ValueError(
                    f"JSON 형식 오류: {path}"
                )

            records.extend(data)

            print(
                f"[로드] {path} | {len(data)}행"
            )

    return records


# ==========================================
# 데이터 키 생성
# ==========================================

def make_key(row):

    return (
        str(row.get("market", "")).upper(),
        str(row.get("code", "")).strip().upper(),
        str(row.get("investor", "")).strip(),
        str(row.get("date", ""))[:10]
    )


# ==========================================
# 종목별 데이터 그룹화
# ==========================================

def load_stock_groups(records):

    groups = defaultdict(list)

    for row in records:

        if not isinstance(row, dict):
            continue

        if not all(
            row.get(key) is not None
            for key in (
                "market",
                "code",
                "investor",
                "date"
            )
        ):
            continue

        key = (
            str(row["market"]).upper(),
            str(row["code"]).strip().upper()
        )

        groups[key].append(row)

    return groups


# ==========================================
# 네이버 API 재조회
# ==========================================

def fetch_fresh_data(stock_key, rows):

    market, code = stock_key

    name = str(
        rows[0].get("name", code)
    )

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


# ==========================================
# 숫자 변환
# ==========================================

def number(value):

    try:

        result = float(value)

        if not (
            result == result
            and abs(result) != float("inf")
        ):
            return None

        return result

    except (TypeError, ValueError):

        return None


# ==========================================
# 값 비교
# ==========================================

def compare_value(old, new, tolerance):

    old_value = number(old)
    new_value = number(new)

    if old_value is None or new_value is None:
        return False

    return (
        abs(old_value - new_value)
        <= tolerance
    )


# ==========================================
# 종목별 정확성 검증
# ==========================================

def verify_stock(stock_key, old_rows):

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
            "duplicate_count": 0,
            "details": []
        }

    # 기존 데이터 인덱스

    old_map = {}
    duplicate_count = 0

    for row in old_rows:

        key = make_key(row)

        if key in old_map:
            duplicate_count += 1

        old_map[key] = row

    # 신규 API 데이터 인덱스

    fresh_map = {}

    for row in fresh_rows:

        key = make_key(row)

        if key in fresh_map:
            continue

        fresh_map[key] = row

    # ======================================
    # 핵심 수정 부분
    # 기존 날짜 + API 날짜 합집합
    # ======================================

    old_dates = {
        str(row["date"])[:10]
        for row in old_rows
        if row.get("date")
    }

    fresh_dates = {
        str(row["date"])[:10]
        for row in fresh_rows
        if row.get("date")
    }

    dates = old_dates | fresh_dates

    # ======================================
    # 투자자별 비교
    # ======================================

    investors = set(
        INVESTOR_ALIASES.keys()
    )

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

            # 기존 데이터 없음

            if old is None:

                details.append({

                    "market": market,
                    "code": code,
                    "investor": investor,
                    "date": traded_date,

                    "status": "RAW_MISSING",

                    "old_quantity": None,
                    "new_quantity": fresh.get(
                        "net_quantity"
                    ),

                    "old_amount": None,
                    "new_amount": fresh.get(
                        "net_amount"
                    )

                })

                continue

            # API 데이터 없음

            if fresh is None:

                details.append({

                    "market": market,
                    "code": code,
                    "investor": investor,
                    "date": traded_date,

                    "status": "API_MISSING",

                    "old_quantity": old.get(
                        "net_quantity"
                    ),

                    "new_quantity": None,

                    "old_amount": old.get(
                        "net_amount"
                    ),

                    "new_amount": None

                })

                continue

            # ==================================
            # 수량 비교
            # ==================================

            quantity_ok = compare_value(
                old.get("net_quantity"),
                fresh.get("net_quantity"),
                QUANTITY_TOLERANCE
            )

            # ==================================
            # 종가 비교
            # ==================================

            price_ok = compare_value(
                old.get("close"),
                fresh.get("close"),
                PRICE_TOLERANCE
            )

            # ==================================
            # 금액 비교
            # ==================================

            amount_ok = compare_value(
                old.get("net_amount"),
                fresh.get("net_amount"),
                AMOUNT_TOLERANCE
            )

            # ==================================
            # 기존 금액 산식 검증
            # ==================================

            old_quantity = number(
                old.get("net_quantity")
            )

            old_close = number(
                old.get("close")
            )

            old_amount = number(
                old.get("net_amount")
            )

            formula_ok = None

            if (
                old_quantity is not None
                and old_close is not None
                and old_amount is not None
            ):

                formula_ok = (
                    abs(
                        old_amount
                        - old_quantity * old_close
                    )
                    <= AMOUNT_TOLERANCE
                )

            # ==================================
            # 최종 판정
            # ==================================

            if (
                quantity_ok
                and price_ok
                and amount_ok
                and formula_ok is True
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

                "old_quantity": old.get(
                    "net_quantity"
                ),

                "new_quantity": fresh.get(
                    "net_quantity"
                ),

                "old_close": old.get("close"),
                "new_close": fresh.get("close"),

                "old_amount": old.get(
                    "net_amount"
                ),

                "new_amount": fresh.get(
                    "net_amount"
                )

            })

    return {

        "code": code,
        "market": market,
        "error": None,

        "duplicate_count": duplicate_count,

        "details": details

    }


# ==========================================
# 메인
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description="투자자 순매수 데이터 정확성 검증"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=30,
        help="검증할 종목 수"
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

    # ======================================
    # 기존 데이터 로드
    # ======================================

    records = load_raw_data()

    if not records:

        raise RuntimeError(
            "검증할 원본 데이터가 없습니다."
        )

    groups = load_stock_groups(records)

    stocks = sorted(
        groups.keys()
    )

    if not args.all:

        stocks = stocks[
            :max(1, args.limit)
        ]

    print()
    print(f"기존 데이터 행: {len(records):,}")
    print(f"검증 대상 종목: {len(stocks):,}")
    print(f"동시 API 요청: {MAX_WORKERS}")

    # ======================================
    # 병렬 검증
    # ======================================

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
                    "duplicate_count": 0,
                    "details": []

                }

            results.append(result)

            if (
                index % 20 == 0
                or index == len(stocks)
            ):

                print(

                    f"진행 {index}/{len(stocks)} "
                    f"| 종목 {stock_key[1]}",

                    flush=True

                )

    # ======================================
    # 결과 집계
    # ======================================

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

    completed_stocks = (
        len(stocks) - len(api_errors)
    )

    finished = datetime.now(
        ZoneInfo("Asia/Seoul")
    )

    timestamp = finished.strftime(
        "%Y%m%d_%H%M%S"
    )

    # ======================================
    # 불일치 CSV 저장
    # ======================================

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

    # ======================================
    # 전체 요약 JSON
    # ======================================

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

    # ======================================
    # 최종 출력
    # ======================================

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

    print(
        f"일치율: {summary['match_rate']}%"
    )

    print("\n결과 저장:")
    print(json_path)

    if mismatch_rows:
        print(csv_path)

    print("\n검증 완료")


if __name__ == "__main__":

    main()
