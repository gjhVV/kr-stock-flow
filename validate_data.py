
import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from datetime import datetime


# ==========================================
# 기본 설정
# ==========================================

DEFAULT_OLD_DIR = "data/raw_backup"
DEFAULT_NEW_DIR = "data/raw"
REPORT_DIR = Path("data/validation")

MARKETS = ("kospi", "kosdaq")
SHARDS = range(9)

ALIASES = {
    "code": ("code", "stock_code", "stockCode", "itemCode"),
    "investor": ("investor", "investor_name", "investorName"),
    "date": (
        "date", "traded_date", "trade_date",
        "localTradedAt", "tradedAt"
    ),
    "net_quantity": (
        "net_quantity", "netQuantity",
        "net_buy_quantity", "netBuyQuantity"
    ),
    "net_amount": (
        "net_amount", "netAmount",
        "net_buy_amount", "netBuyAmount"
    ),
}

NUMERIC_TOLERANCE = 1e-9


# ==========================================
# 공통 함수
# ==========================================

def get_field(row, aliases):
    for key in aliases:
        if key in row and row[key] is not None:
            return row[key]
    return None


def normalize_code(value):
    if value is None:
        return None

    code = str(value).strip().upper()

    if re.fullmatch(r"\d+\.0", code):
        code = code[:-2]

    if not re.fullmatch(r"[0-9A-Z]{6}", code):
        return None

    return code


def normalize_date(value):
    if value is None:
        return None

    value = str(value).strip()

    try:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).date().isoformat()
    except ValueError:
        return None


def normalize_number(value):
    try:
        number = float(
            str(value).replace(",", "").strip()
        )

        if not math.isfinite(number):
            return None

        return number

    except (ValueError, TypeError):
        return None


def record_key(row):
    code = normalize_code(
        get_field(row, ALIASES["code"])
    )

    investor = get_field(
        row, ALIASES["investor"]
    )

    traded_date = normalize_date(
        get_field(row, ALIASES["date"])
    )

    if not code or not investor or not traded_date:
        return None

    return (
        code,
        str(investor).strip(),
        traded_date
    )


# ==========================================
# 파일 읽기
# ==========================================

def load_market_data(directory):

    directory = Path(directory)

    if not directory.exists():
        raise FileNotFoundError(
            f"데이터 폴더가 없습니다: {directory}"
        )

    records = []
    file_stats = {}
    errors = []

    for market in MARKETS:

        for shard in SHARDS:

            filename = (
                f"{market}_{shard}.json"
            )

            path = directory / filename

            if not path.exists():
                errors.append(
                    f"파일 누락: {path}"
                )
                continue

            try:
                with open(
                    path, "r", encoding="utf-8"
                ) as f:
                    data = json.load(f)

                if not isinstance(data, list):
                    raise ValueError(
                        "JSON 최상위 구조가 리스트가 아닙니다."
                    )

                if not all(
                    isinstance(row, dict)
                    for row in data
                ):
                    raise ValueError(
                        "데이터에 객체가 아닌 항목이 있습니다."
                    )

                records.extend(data)

                file_stats[filename] = len(data)

            except Exception as e:
                errors.append(
                    f"파일 읽기 실패: {path} - {e}"
                )

    return records, file_stats, errors


# ==========================================
# 데이터 정규화 및 중복 검사
# ==========================================

def prepare_records(records):

    indexed = {}
    duplicates = []
    invalid = []

    for index, row in enumerate(records):

        key = record_key(row)

        if key is None:
            invalid.append({
                "index": index,
                "record": row,
                "reason": "종목코드, 투자자 또는 거래일 확인 실패"
            })
            continue

        quantity = normalize_number(
            get_field(row, ALIASES["net_quantity"])
        )

        amount = normalize_number(
            get_field(row, ALIASES["net_amount"])
        )

        if quantity is None or amount is None:
            invalid.append({
                "index": index,
                "record": row,
                "reason": "순매수 수량 또는 금액 확인 실패"
            })
            continue

        normalized = {
            "code": key[0],
            "investor": key[1],
            "date": key[2],
            "net_quantity": quantity,
            "net_amount": amount
        }

        if key in indexed:
            duplicates.append({
                "key": key,
                "first": indexed[key],
                "duplicate": normalized
            })
        else:
            indexed[key] = normalized

    return indexed, duplicates, invalid


# ==========================================
# 데이터 비교
# ==========================================

def compare_data(old_data, new_data):

    old_keys = set(old_data)
    new_keys = set(new_data)

    common_keys = old_keys & new_keys

    missing = old_keys - new_keys
    added = new_keys - old_keys

    differences = []

    for key in sorted(common_keys):

        old = old_data[key]
        new = new_data[key]

        quantity_diff = (
            new["net_quantity"]
            - old["net_quantity"]
        )

        amount_diff = (
            new["net_amount"]
            - old["net_amount"]
        )

        quantity_match = math.isclose(
            old["net_quantity"],
            new["net_quantity"],
            rel_tol=NUMERIC_TOLERANCE,
            abs_tol=NUMERIC_TOLERANCE
        )

        amount_match = math.isclose(
            old["net_amount"],
            new["net_amount"],
            rel_tol=NUMERIC_TOLERANCE,
            abs_tol=NUMERIC_TOLERANCE
        )

        if not quantity_match or not amount_match:

            differences.append({
                "code": key[0],
                "investor": key[1],
                "date": key[2],
                "old": {
                    "net_quantity": old["net_quantity"],
                    "net_amount": old["net_amount"]
                },
                "new": {
                    "net_quantity": new["net_quantity"],
                    "net_amount": new["net_amount"]
                },
                "difference": {
                    "net_quantity": quantity_diff,
                    "net_amount": amount_diff
                }
            })

    return {
        "common_count": len(common_keys),
        "missing": missing,
        "added": added,
        "differences": differences
    }


# ==========================================
# 결과 저장
# ==========================================

def save_report(report):

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    output = (
        REPORT_DIR / "validation_report.json"
    )

    temp = output.with_suffix(".tmp")

    with open(
        temp, "w", encoding="utf-8"
    ) as f:

        json.dump(
            report,
            f,
            ensure_ascii=False,
            indent=2
        )

    temp.replace(output)

    return output


# ==========================================
# 메인 실행
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description="투자자 데이터 일치 검증"
    )

    parser.add_argument(
        "--old-dir",
        default=DEFAULT_OLD_DIR
    )

    parser.add_argument(
        "--new-dir",
        default=DEFAULT_NEW_DIR
    )

    args = parser.parse_args()

    print("=" * 45)
    print(" 투자자 데이터 일치 검증")
    print("=" * 45)

    print("\n[1] 기존 데이터 읽기")

    old_records, old_files, old_errors = (
        load_market_data(args.old_dir)
    )

    print(
        f"기존 데이터: {len(old_records):,}행"
    )

    print("\n[2] 신규 데이터 읽기")

    new_records, new_files, new_errors = (
        load_market_data(args.new_dir)
    )

    print(
        f"신규 데이터: {len(new_records):,}행"
    )

    print("\n[3] 데이터 정규화")

    old_data, old_duplicates, old_invalid = (
        prepare_records(old_records)
    )

    new_data, new_duplicates, new_invalid = (
        prepare_records(new_records)
    )

    print(
        f"기존 유효 데이터: {len(old_data):,}행"
    )

    print(
        f"신규 유효 데이터: {len(new_data):,}행"
    )

    print("\n[4] 동일 종목·투자자·거래일 비교")

    result = compare_data(
        old_data,
        new_data
    )

    errors = old_errors + new_errors

    passed = (
        not errors
        and len(old_files) == 18
        and len(new_files) == 18
        and not old_duplicates
        and not new_duplicates
        and not old_invalid
        and not new_invalid
        and not result["missing"]
        and not result["differences"]
    )

    report = {
        "created_at": datetime.now().isoformat(),
        "old_directory": args.old_dir,
        "new_directory": args.new_dir,
        "summary": {
            "old_rows": len(old_records),
            "new_rows": len(new_records),
            "old_valid_rows": len(old_data),
            "new_valid_rows": len(new_data),
            "common_rows": result["common_count"],
            "missing_rows": len(result["missing"]),
            "added_rows": len(result["added"]),
            "differences": len(result["differences"]),
            "old_duplicates": len(old_duplicates),
            "new_duplicates": len(new_duplicates),
            "old_invalid": len(old_invalid),
            "new_invalid": len(new_invalid),
            "file_errors": len(errors)
        },
        "old_file_stats": old_files,
        "new_file_stats": new_files,
        "missing_records": [
            list(key) for key in sorted(result["missing"])
        ],
        "added_records": [
            list(key) for key in sorted(result["added"])
        ],
        "differences": result["differences"],
        "old_duplicates": old_duplicates,
        "new_duplicates": new_duplicates,
        "old_invalid": old_invalid,
        "new_invalid": new_invalid,
        "file_errors": errors,
        "result": (
            "PASS" if passed else "CHECK_REQUIRED"
        )
    }

    print("\n" + "=" * 45)
    print(" 최종 검증 결과")
    print("=" * 45)

    print(
        f"공통 비교 데이터: {result['common_count']:,}"
    )

    print(
        f"기존에만 존재: {len(result['missing']):,}"
    )

    print(
        f"신규에만 존재: {len(result['added']):,}"
    )

    print(
        f"수량·금액 불일치: {len(result['differences']):,}"
    )

    print(
        f"기존 중복: {len(old_duplicates):,}"
    )

    print(
        f"신규 중복: {len(new_duplicates):,}"
    )

    print(
        f"기존 형식 오류: {len(old_invalid):,}"
    )

    print(
        f"신규 형식 오류: {len(new_invalid):,}"
    )

    print(
        f"파일 오류: {len(errors):,}"
    )

    print("\n결과:", report["result"])

    report_path = save_report(report)

    print(
        f"\n검증 보고서 저장: {report_path}"
    )

    if not passed:
        sys.exit(1)


if __name__ == "__main__":
    main()

