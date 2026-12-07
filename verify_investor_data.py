
import os
import re
import json
import csv
import math
import argparse
import time

from datetime import datetime
from zoneinfo import ZoneInfo
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from naver_client import get_investor_data
from analyzer import normalize_rows, INVESTOR_ALIASES


# ==========================================
# 설정
# ==========================================

RAW_DIR = "data/raw"
OUTPUT_DIR = "data/verification"

DEFAULT_WORKERS = 3

QUANTITY_TOLERANCE = 0.0001
AMOUNT_TOLERANCE = 1.0
PRICE_TOLERANCE = 0.01

KST = ZoneInfo("Asia/Seoul")


# ==========================================
# 시간
# ==========================================

def now_korea():
    return datetime.now(KST)


# ==========================================
# 숫자 변환
# ==========================================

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


# ==========================================
# 종목코드 정규화
# ==========================================

def normalize_code(value):

    if value is None:
        return None

    code = str(value).strip().upper()

    if re.fullmatch(r"\d+\.0", code):
        code = code[:-2]

    if re.fullmatch(r"\d{1,6}", code):
        return code.zfill(6)

    if re.fullmatch(r"[A-Z0-9]{6}", code):
        return code

    return None


# ==========================================
# 날짜 정규화
# ==========================================

def normalize_date(value):

    if not value:
        return None

    value = str(value).strip()

    try:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).date().isoformat()

    except ValueError:

        if re.fullmatch(r"\d{8}", value):

            return (
                f"{value[:4]}-{value[4:6]}-{value[6:]}"
            )

        return None


# ==========================================
# 투자자명 정규화
# ==========================================

def investor_alias_map():

    aliases = {}

    for canonical, names in INVESTOR_ALIASES.items():

        aliases[str(canonical).strip()] = str(canonical).strip()

        if isinstance(names, (list, tuple, set)):

            for name in names:

                aliases[str(name).strip()] = str(canonical).strip()

        elif isinstance(names, str):

            aliases[names.strip()] = str(canonical).strip()

    return aliases


INVESTOR_MAP = investor_alias_map()


def normalize_investor(value):

    if value is None:
        return None

    name = str(value).strip()

    return INVESTOR_MAP.get(name, name)


# ==========================================
# 공통 데이터 키
# ==========================================

def make_key(row):

    market = str(
        row.get("market", "")
    ).strip().upper()

    code = normalize_code(
        row.get("code")
    )

    investor = normalize_investor(
        row.get("investor")
    )

    traded_date = normalize_date(
        row.get("date")
    )

    if not all([
        market,
        code,
        investor,
        traded_date
    ]):
        return None

    return (
        market,
        code,
        investor,
        traded_date
    )


# ==========================================
# 기존 원본 데이터 로드
# ==========================================

def load_raw_data():

    records = []
    file_stats = {}
    errors = []

    for market in ("kospi", "kosdaq"):

        for shard in range(9):

            filename = f"{market}_{shard}.json"

            path = os.path.join(
                RAW_DIR,
                filename
            )

            if not os.path.exists(path):

                errors.append(
                    f"파일 없음: {path}"
                )

                print(
                    f"[경고] 파일 없음: {path}"
                )

                continue

            try:

                with open(
                    path,
                    "r",
                    encoding="utf-8"
                ) as f:

                    data = json.load(f)

                if not isinstance(data, list):

                    raise ValueError(
                        "JSON 최상위 구조가 리스트가 아닙니다."
                    )

                valid_rows = [
                    row for row in data
                    if isinstance(row, dict)
                ]

                invalid_count = (
                    len(data) - len(valid_rows)
                )

                if invalid_count:

                    errors.append(
                        f"{filename}: 객체가 아닌 항목 "
                        f"{invalid_count}개"
                    )

                records.extend(valid_rows)

                file_stats[filename] = {
                    "rows": len(valid_rows),
                    "invalid_rows": invalid_count
                }

                print(
                    f"[로드] {filename}: "
                    f"{len(valid_rows):,}행"
                )

            except Exception as e:

                errors.append(
                    f"{path}: {str(e)}"
                )

    return records, file_stats, errors


# ==========================================
# 종목별 데이터 그룹화
# ==========================================

def load_stock_groups(records):

    groups = defaultdict(list)
    invalid = []

    for index, row in enumerate(records):

        key = make_key(row)

        if key is None:

            invalid.append({
                "index": index,
                "record": row,
                "reason": "필수 필드 정규화 실패"
            })

            continue

        market, code, investor, traded_date = key

        groups[(market, code)].append(row)

    return groups, invalid


# ==========================================
# API 조회
# ==========================================

def fetch_fresh_data(stock_key, old_rows):

    market, code = stock_key

    name = str(
        old_rows[0].get("name", code)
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

    if not isinstance(fresh_rows, list):
        raise ValueError("API 정규화 결과가 리스트가 아닙니다.")

    return fresh_rows


# ==========================================
# 숫자 비교
# ==========================================

def compare_value(old, new, tolerance):

    old_value = number(old)
    new_value = number(new)

    if old_value is None or new_value is None:
        return None

    return (
        abs(old_value - new_value)
        <= tolerance
    )


# ==========================================
# 데이터 인덱스 생성
# ==========================================

def build_index(rows):

    indexed = defaultdict(list)
    invalid = []

    for index, row in enumerate(rows):

        key = make_key(row)

        if key is None:

            invalid.append({
                "index": index,
                "record": row,
                "reason": "키 생성 실패"
            })

            continue

        indexed[key].append(row)

    return indexed, invalid


# ==========================================
# 중복 데이터 비교
# ==========================================

def find_duplicates(indexed):

    duplicates = []

    for key, rows in indexed.items():

        if len(rows) > 1:

            duplicates.append({

                "key": list(key),

                "count": len(rows),

                "records": rows

            })

    return duplicates


# ==========================================
# 종목별 검증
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
            "details": [],
            "old_duplicates": [],
            "fresh_duplicates": [],
            "invalid": []

        }

    old_map, old_invalid = build_index(
        old_rows
    )

    fresh_map, fresh_invalid = build_index(
        fresh_rows
    )

    old_duplicates = find_duplicates(
        old_map
    )

    fresh_duplicates = find_duplicates(
        fresh_map
    )

    details = []

    all_keys = sorted(
        set(old_map) | set(fresh_map)
    )

    for key in all_keys:

        _, _, investor, traded_date = key

        old_list = old_map.get(key, [])
        fresh_list = fresh_map.get(key, [])

        old = old_list[0] if old_list else None
        fresh = fresh_list[0] if fresh_list else None

        # 기존 데이터 없음

        if old is None:

            details.append({

                "market": market,
                "code": code,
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

                "market": market,
                "code": code,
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

        # 기존 금액 산식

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

        if all(
            value is not None
            for value in (
                old_quantity,
                old_close,
                old_amount
            )
        ):

            formula_ok = (
                abs(
                    old_amount
                    - old_quantity * old_close
                )
                <= AMOUNT_TOLERANCE
            )

        # 모든 비교 필드가 존재하는지 검사

        comparable = all(
            value is not None
            for value in (
                quantity_ok,
                price_ok,
                amount_ok
            )
        )

        if not comparable:

            status = "INVALID_VALUE"

        elif (
            quantity_ok
            and price_ok
            and amount_ok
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

            "old_quantity": old.get("net_quantity"),
            "new_quantity": fresh.get("net_quantity"),

            "old_close": old.get("close"),
            "new_close": fresh.get("close"),

            "old_amount": old.get("net_amount"),
            "new_amount": fresh.get("net_amount"),

            "old_formula_ok": formula_ok,

            "old_duplicate_count": len(old_list),
            "api_duplicate_count": len(fresh_list)

        })

    return {

        "code": code,
        "market": market,

        "error": None,

        "details": details,

        "old_duplicates": old_duplicates,

        "fresh_duplicates": fresh_duplicates,

        "invalid": old_invalid + fresh_invalid

    }


# ==========================================
# JSON 저장
# ==========================================

def save_json(path, data):

    os.makedirs(
        os.path.dirname(path),
        exist_ok=True
    )

    temp_path = path + ".tmp"

    with open(
        temp_path,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2,
            default=str
        )

    os.replace(
        temp_path,
        path
    )


# ==========================================
# CSV 저장
# ==========================================

def save_csv(path, rows):

    if not rows:
        return False

    fields = sorted({

        key
        for row in rows
        for key in row

    })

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

    return True


# ==========================================
# 메인
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description="투자자 데이터 정확성 검증"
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

    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help="동시 API 요청 수"
    )

    args = parser.parse_args()

    if args.workers < 1 or args.workers > 10:
        parser.error("--workers는 1~10 사이여야 합니다.")

    os.makedirs(
        OUTPUT_DIR,
        exist_ok=True
    )

    started = now_korea()

    start_timer = time.perf_counter()

    print("=" * 55)
    print("투자자 데이터 정확성 검증")
    print("=" * 55)

    # 1. 기존 데이터

    print("\n[1] 기존 원본 데이터 로드")

    records, file_stats, file_errors = (
        load_raw_data()
    )

    if not records:

        raise RuntimeError(
            "검증할 원본 데이터가 없습니다."
        )

    # 2. 종목 그룹화

    print("\n[2] 종목별 그룹화")

    groups, invalid_records = load_stock_groups(
        records
    )

    stocks = sorted(
        groups.keys()
    )

    if not args.all:

        stocks = stocks[
            :max(1, args.limit)
        ]

    print("원본 데이터:", f"{len(records):,}")
    print("전체 종목:", f"{len(groups):,}")
    print("검증 대상:", f"{len(stocks):,}")
    print("동시 요청:", args.workers)

    # 3. API 검증

    print("\n[3] 네이버 API 재조회 및 비교")

    results = []

    with ThreadPoolExecutor(
        max_workers=args.workers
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
                    "details": [],
                    "old_duplicates": [],
                    "fresh_duplicates": [],
                    "invalid": []

                }

            results.append(result)

            if (
                index % 20 == 0
                or index == len(stocks)
            ):

                elapsed = (
                    time.perf_counter() - start_timer
                )

                speed = (
                    index / elapsed
                    if elapsed > 0 else 0
                )

                print(
                    f"[진행 {index}/{len(stocks)}] "
                    f"속도 {speed:.1f}종목/초",
                    flush=True
                )

    # 4. 결과 집계

    print("\n[4] 결과 집계")

    all_details = []

    api_errors = []
    old_duplicates = []
    fresh_duplicates = []
    invalid_rows = []

    for result in results:

        if result.get("error"):

            api_errors.append({

                "market": result["market"],
                "code": result["code"],
                "error": result["error"]

            })

            continue

        all_details.extend(
            result.get("details", [])
        )

        old_duplicates.extend(
            result.get("old_duplicates", [])
        )

        fresh_duplicates.extend(
            result.get("fresh_duplicates", [])
        )

        invalid_rows.extend(
            result.get("invalid", [])
        )

    counts = Counter(
        row["status"]
        for row in all_details
    )

    matched = counts["MATCH"]
    mismatched = counts["MISMATCH"]

    raw_missing = counts["RAW_MISSING"]
    api_missing = counts["API_MISSING"]

    invalid_values = counts["INVALID_VALUE"]

    completed_stocks = (
        len(stocks) - len(api_errors)
    )

    elapsed = round(
        time.perf_counter() - start_timer,
        2
    )

    finished = now_korea()

    timestamp = finished.strftime(
        "%Y%m%d_%H%M%S"
    )

    # 5. CSV 저장

    print("\n[5] 결과 파일 저장")

    mismatch_rows = [

        row for row in all_details

        if row["status"] != "MATCH"

    ]

    csv_path = os.path.join(
        OUTPUT_DIR,
        f"investor_mismatches_{timestamp}.csv"
    )

    csv_saved = save_csv(
        csv_path,
        mismatch_rows
    )

    # API 오류 CSV

    error_csv = os.path.join(
        OUTPUT_DIR,
        f"investor_api_errors_{timestamp}.csv"
    )

    save_csv(
        error_csv,
        api_errors
    )

    # 6. 전체 요약

    compared = (
        matched + mismatched
    )

    summary = {

        "started_at": started.isoformat(),

        "finished_at": finished.isoformat(),

        "elapsed_seconds": elapsed,

        "total_raw_rows": len(records),

        "total_stocks": len(groups),

        "target_stocks": len(stocks),

        "completed_stocks": completed_stocks,

        "api_errors": len(api_errors),

        "compared_records": len(all_details),

        "matched": matched,

        "mismatched": mismatched,

        "raw_missing": raw_missing,

        "api_missing": api_missing,

        "invalid_values": invalid_values,

        "duplicate_raw_rows": sum(
            max(0, item["count"] - 1)
            for item in old_duplicates
        ),

        "duplicate_api_rows": sum(
            max(0, item["count"] - 1)
            for item in fresh_duplicates
        ),

        "invalid_raw_rows": len(invalid_records),

        "invalid_comparison_rows": len(invalid_rows),

        "file_errors": len(file_errors),

        "match_rate": round(
            matched / compared * 100,
            2
        ) if compared else 0,

        "files": file_stats,

        "file_error_details": file_errors,

        "api_error_details": api_errors,

        "result": (
            "PASS"
            if (
                not api_errors
                and not file_errors
                and not invalid_records
                and not invalid_rows
                and not old_duplicates
                and not fresh_duplicates
                and not mismatched
                and not raw_missing
                and not invalid_values
            )
            else "CHECK_REQUIRED"
        )

    }

    # 7. JSON 상세 저장

    json_path = os.path.join(
        OUTPUT_DIR,
        f"investor_verification_{timestamp}.json"
    )

    save_json(
        json_path,
        {

            "summary": summary,

            "details": all_details,

            "old_duplicates": old_duplicates,

            "api_duplicates": fresh_duplicates,

            "invalid_raw_records": invalid_records,

            "invalid_api_records": invalid_rows,

            "api_errors": api_errors

        }
    )

    # 최신 결과도 별도 저장

    latest_path = os.path.join(
        OUTPUT_DIR,
        "latest_verification.json"
    )

    save_json(
        latest_path,
        {

            "summary": summary,

            "details": all_details,

            "old_duplicates": old_duplicates,

            "api_duplicates": fresh_duplicates,

            "invalid_raw_records": invalid_records,

            "invalid_api_records": invalid_rows,

            "api_errors": api_errors

        }
    )

    # 8. 최종 결과

    print("\n" + "=" * 55)
    print("투자자 데이터 검증 완료")
    print("=" * 55)

    print("대상 종목:", len(stocks))
    print("조회 성공:", completed_stocks)
    print("API 실패:", len(api_errors))

    print("비교 데이터:", len(all_details))

    print("일치:", matched)
    print("불일치:", mismatched)

    print("기존 데이터 누락:", raw_missing)
    print("API 데이터 누락:", api_missing)

    print("잘못된 값:", invalid_values)

    print("기존 중복:", summary["duplicate_raw_rows"])
    print("API 중복:", summary["duplicate_api_rows"])

    print("일치율:", f"{summary['match_rate']}%")

    print("소요 시간:", f"{elapsed}초")

    print("\n최종 판정:", summary["result"])

    print("\n저장 파일:")
    print(json_path)
    print(latest_path)

    if csv_saved:
        print(csv_path)

    if api_errors:
        print(error_csv)


if __name__ == "__main__":
    main()
