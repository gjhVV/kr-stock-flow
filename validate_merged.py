
import argparse
import csv
import json
import math
import sys
import time

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from naver_client import get_investor_data
from analyzer import normalize_rows


# ==========================================
# 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

MERGED_FILE = BASE_DIR / "data" / "merged.json"
OUTPUT_DIR = BASE_DIR / "data" / "verification"

MAX_WORKERS = 3

QUANTITY_TOLERANCE = 0.0001
PRICE_TOLERANCE = 0.01
AMOUNT_TOLERANCE = 1.0

KST = ZoneInfo("Asia/Seoul")


# ==========================================
# 공통 함수
# ==========================================

def now_korea():
    return datetime.now(KST).isoformat(timespec="seconds")


def normalize_code(value):

    if value is None:
        return None

    code = str(value).strip().upper()

    if code.endswith(".0"):
        code = code[:-2]

    if code.isdigit():
        code = code.zfill(6)

    return code


def normalize_date(value):

    if value is None:
        return None

    try:
        return datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        ).date().isoformat()

    except (ValueError, TypeError):
        return None


def number(value):

    if value is None:
        return None

    try:

        result = float(
            str(value).replace(",", "").strip()
        )

        if not math.isfinite(result):
            return None

        return result

    except (ValueError, TypeError):
        return None


def compare_value(old, new, tolerance):

    old_value = number(old)
    new_value = number(new)

    if old_value is None or new_value is None:
        return False

    return abs(old_value - new_value) <= tolerance


def make_key(row):

    code = normalize_code(row.get("code"))

    investor = row.get("investor")

    date = normalize_date(row.get("date"))

    if not code or not investor or not date:
        return None

    return (
        code,
        str(investor).strip(),
        date
    )


# ==========================================
# merged.json 로드
# ==========================================

def load_merged():

    if not MERGED_FILE.exists():

        raise FileNotFoundError(
            f"merged.json 파일 없음: {MERGED_FILE}"
        )

    print("\n[1] merged.json 읽기")

    with open(
        MERGED_FILE,
        "r",
        encoding="utf-8"
    ) as f:

        records = json.load(f)

    if not isinstance(records, list):

        raise ValueError(
            "merged.json 최상위 구조는 배열이어야 합니다."
        )

    print(f"전체 레코드: {len(records):,}")

    return records


# ==========================================
# 종목별 그룹화
# ==========================================

def group_stocks(records):

    groups = defaultdict(list)

    invalid = []

    for index, row in enumerate(records):

        if not isinstance(row, dict):
            invalid.append(index)
            continue

        code = normalize_code(row.get("code"))

        if not code:
            invalid.append(index)
            continue

        groups[code].append(row)

    return groups, invalid


# ==========================================
# 종목별 중복 검사
# ==========================================

def index_records(records):

    indexed = {}
    duplicates = []

    for row in records:

        key = make_key(row)

        if key is None:
            continue

        if key in indexed:

            duplicates.append({
                "key": list(key),
                "first": indexed[key],
                "duplicate": row
            })

        else:

            indexed[key] = row

    return indexed, duplicates


# ==========================================
# 네이버 API 재조회
# ==========================================

def fetch_fresh_data(code, old_rows):

    first = old_rows[0]

    name = first.get("name", code)

    market = str(
        first.get("market", "")
    ).upper()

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

    if not isinstance(fresh_rows, list):
        raise ValueError("API 정규화 결과가 리스트가 아닙니다.")

    return fresh_rows


# ==========================================
# 종목별 검증
# ==========================================

def verify_stock(code, old_rows):

    try:

        fresh_rows = fetch_fresh_data(
            code,
            old_rows
        )

    except Exception as e:

        return {
            "code": code,
            "status": "API_ERROR",
            "error": str(e),
            "details": [],
            "old_duplicates": 0,
            "api_duplicates": 0
        }

    old_map, old_duplicates = index_records(
        old_rows
    )

    fresh_map, fresh_duplicates = index_records(
        fresh_rows
    )

    all_keys = sorted(
        set(old_map) | set(fresh_map)
    )

    details = []

    for key in all_keys:

        row_code, investor, traded_date = key

        old = old_map.get(key)
        fresh = fresh_map.get(key)

        # 기존 데이터 없음

        if old is None:

            details.append({

                "code": row_code,
                "investor": investor,
                "date": traded_date,

                "status": "RAW_MISSING",

                "old_quantity": None,
                "new_quantity": fresh.get("net_quantity"),

                "old_close": None,
                "new_close": fresh.get("close"),

                "old_amount": None,
                "new_amount": fresh.get("net_amount")

            })

            continue

        # API 데이터 없음

        if fresh is None:

            details.append({

                "code": row_code,
                "investor": investor,
                "date": traded_date,

                "status": "API_MISSING",

                "old_quantity": old.get("net_quantity"),
                "new_quantity": None,

                "old_close": old.get("close"),
                "new_close": None,

                "old_amount": old.get("net_amount"),
                "new_amount": None

            })

            continue

        # 수량 비교

        quantity_ok = compare_value(
            old.get("net_quantity"),
            fresh.get("net_quantity"),
            QUANTITY_TOLERANCE
        )

        # 종가 비교

        price_ok = compare_value(
            old.get("close"),
            fresh.get("close"),
            PRICE_TOLERANCE
        )

        # 금액 비교

        amount_ok = compare_value(
            old.get("net_amount"),
            fresh.get("net_amount"),
            AMOUNT_TOLERANCE
        )

        # 기존 데이터 금액 산식 검증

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
                    old_amount -
                    old_quantity * old_close
                ) <= AMOUNT_TOLERANCE
            )

        # 최종 판정

        status = (
            "MATCH"
            if quantity_ok and price_ok and amount_ok
            else "MISMATCH"
        )

        details.append({

            "code": row_code,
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

        "status": "SUCCESS",

        "error": None,

        "details": details,

        "old_duplicates": len(old_duplicates),

        "api_duplicates": len(fresh_duplicates)

    }


# ==========================================
# 결과 저장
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


def save_csv(path, rows):

    if not rows:
        return

    fields = list(rows[0].keys())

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
        writer.writerows(rows)


# ==========================================
# 메인
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description="merged.json 투자자 데이터 정확성 검증"
    )

    parser.add_argument(
        "--code",
        help="특정 종목코드만 검증"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=30,
        help="검증할 종목 수 (기본 30)"
    )

    parser.add_argument(
        "--all",
        action="store_true",
        help="전체 종목 검증"
    )

    parser.add_argument(
        "--workers",
        type=int,
        default=MAX_WORKERS,
        help="동시 API 요청 수"
    )

    parser.add_argument(
        "--fail-on-mismatch",
        action="store_true",
        help="불일치 또는 API 오류 발생 시 종료 코드 1"
    )

    args = parser.parse_args()

    if args.workers < 1 or args.workers > 10:
        parser.error("--workers는 1~10 사이여야 합니다.")

    if args.limit < 1:
        parser.error("--limit은 1 이상이어야 합니다.")

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    started = time.perf_counter()

    started_at = now_korea()

    print("=" * 55)
    print("MERGED 투자자 데이터 정확성 검증")
    print("=" * 55)

    # 1. 원본 로드

    records = load_merged()

    if not records:
        raise RuntimeError("merged.json 데이터가 비어 있습니다.")

    # 2. 종목별 그룹화

    print("\n[2] 종목별 데이터 그룹화")

    groups, invalid = group_stocks(records)

    stocks = sorted(groups.keys())

    print(f"전체 종목: {len(stocks):,}")
    print(f"잘못된 레코드: {len(invalid):,}")

    # 3. 검증 대상 결정

    if args.code:

        code = normalize_code(args.code)

        if code not in groups:
            raise ValueError(
                f"종목코드 {code} 데이터가 없습니다."
            )

        stocks = [code]

    elif not args.all:

        stocks = stocks[:args.limit]

    print("\n[3] 검증 설정")

    print("검증 대상 종목:", len(stocks))
    print("동시 API 요청:", args.workers)

    # 4. 병렬 API 검증

    print("\n[4] 네이버 API 재조회 및 비교")

    results = []

    with ThreadPoolExecutor(
        max_workers=args.workers
    ) as executor:

        futures = {

            executor.submit(
                verify_stock,
                code,
                groups[code]
            ): code

            for code in stocks

        }

        for index, future in enumerate(
            as_completed(futures),
            1
        ):

            code = futures[future]

            try:
                result = future.result()

            except Exception as e:

                result = {
                    "code": code,
                    "status": "API_ERROR",
                    "error": str(e),
                    "details": [],
                    "old_duplicates": 0,
                    "api_duplicates": 0
                }

            results.append(result)

            if index % 10 == 0 or index == len(stocks):

                print(
                    f"[진행 {index}/{len(stocks)}] "
                    f"종목 {code} "
                    f"| API 오류 "
                    f"{sum(r['status'] == 'API_ERROR' for r in results)}",
                    flush=True
                )

    # 5. 결과 집계

    print("\n[5] 검증 결과 집계")

    all_details = []

    api_errors = []

    old_duplicates = 0
    api_duplicates = 0

    for result in results:

        if result["status"] == "API_ERROR":
            api_errors.append(result)
            continue

        all_details.extend(
            result["details"]
        )

        old_duplicates += result["old_duplicates"]
        api_duplicates += result["api_duplicates"]

    counts = defaultdict(int)

    for row in all_details:
        counts[row["status"]] += 1

    matched = counts["MATCH"]
    mismatched = counts["MISMATCH"]
    raw_missing = counts["RAW_MISSING"]
    api_missing = counts["API_MISSING"]

    compared = matched + mismatched

    match_rate = (
        round(matched / compared * 100, 2)
        if compared else 0
    )

    elapsed = round(
        time.perf_counter() - started,
        2
    )

    finished_at = now_korea()

    # 6. 파일 저장

    timestamp = datetime.now(KST).strftime(
        "%Y%m%d_%H%M%S"
    )

    mismatch_rows = [
        row for row in all_details
        if row["status"] != "MATCH"
    ]

    summary = {

        "created_at": finished_at,
        "started_at": started_at,
        "elapsed_seconds": elapsed,

        "source_file": str(MERGED_FILE),

        "total_raw_rows": len(records),

        "total_stocks": len(groups),

        "target_stocks": len(stocks),

        "completed_stocks": len(stocks) - len(api_errors),

        "api_errors": len(api_errors),

        "compared_records": compared,

        "matched": matched,

        "mismatched": mismatched,

        "raw_missing": raw_missing,

        "api_missing": api_missing,

        "old_duplicates": old_duplicates,

        "api_duplicates": api_duplicates,

        "invalid_records": len(invalid),

        "match_rate": match_rate,

        "errors": api_errors,

        "result": (
            "PASS"
            if (
                not api_errors
                and not mismatched
                and not raw_missing
                and not api_missing
                and not old_duplicates
                and not api_duplicates
                and not invalid
            )
            else "CHECK_REQUIRED"
        )

    }

    json_path = (
        OUTPUT_DIR /
        f"merged_validation_{timestamp}.json"
    )

    csv_path = (
        OUTPUT_DIR /
        f"merged_mismatches_{timestamp}.csv"
    )

    save_json(json_path, {
        "summary": summary,
        "details": all_details,
        "invalid_record_indexes": invalid
    })

    if mismatch_rows:
        save_csv(csv_path, mismatch_rows)

    # 7. 최종 출력

    print("\n" + "=" * 55)
    print("최종 검증 결과")
    print("=" * 55)

    print(f"전체 원본 행: {len(records):,}")
    print(f"전체 종목: {len(groups):,}")
    print(f"검증 종목: {len(stocks):,}")

    print(f"API 조회 성공: {summary['completed_stocks']:,}")
    print(f"API 오류: {len(api_errors):,}")

    print(f"비교 레코드: {compared:,}")

    print(f"일치: {matched:,}")
    print(f"불일치: {mismatched:,}")

    print(f"기존 데이터 누락: {raw_missing:,}")
    print(f"API 데이터 누락: {api_missing:,}")

    print(f"기존 중복: {old_duplicates:,}")
    print(f"API 중복: {api_duplicates:,}")

    print(f"형식 오류: {len(invalid):,}")

    print(f"일치율: {match_rate}%")

    print(f"소요 시간: {elapsed}초")

    print("\n검증 판정:", summary["result"])

    print("\n저장 파일:")
    print(json_path)

    if mismatch_rows:
        print(csv_path)

    print("\n검증 종료")

    if args.fail_on_mismatch and summary["result"] != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()

