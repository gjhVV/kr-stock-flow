
import argparse
import json
import math
import re
import sys

from pathlib import Path
from datetime import datetime
from collections import Counter


# ==========================================
# 기본 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

DEFAULT_OLD_FILE = (
    BASE_DIR / "data" / "existing_entries.json"
)

DEFAULT_NEW_FILE = (
    BASE_DIR / "data" / "new_entries.json"
)

DEFAULT_MERGED_FILE = (
    BASE_DIR / "data" / "merged.json"
)

REPORT_DIR = (
    BASE_DIR / "data" / "validation"
)

NUMERIC_TOLERANCE = 1e-9

ALIASES = {
    "code": (
        "code",
        "stock_code",
        "stockCode",
        "itemCode",
        "item_code"
    ),

    "investor": (
        "investor",
        "investor_name",
        "investorName"
    ),

    "date": (
        "date",
        "traded_date",
        "trade_date",
        "localTradedAt",
        "tradedAt"
    ),

    "net_quantity": (
        "net_quantity",
        "netQuantity",
        "net_buy_quantity",
        "netBuyQuantity"
    ),

    "net_amount": (
        "net_amount",
        "netAmount",
        "net_buy_amount",
        "netBuyAmount"
    )
}


# ==========================================
# 시간
# ==========================================

def now():

    return datetime.now().astimezone().isoformat(
        timespec="seconds"
    )


# ==========================================
# 필드 추출
# ==========================================

def get_field(row, aliases):

    for key in aliases:

        if key in row and row[key] is not None:
            return row[key]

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

    if not re.fullmatch(r"[0-9A-Z]{6}", code):
        return None

    return code


# ==========================================
# 거래일 정규화
# ==========================================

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


# ==========================================
# 숫자 정규화
# ==========================================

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


# ==========================================
# JSON 파일 읽기
# ==========================================

def load_json_file(path):

    path = Path(path)

    if not path.exists():

        raise FileNotFoundError(
            f"데이터 파일이 없습니다: {path}"
        )

    with open(
        path,
        "r",
        encoding="utf-8"
    ) as f:

        data = json.load(f)

    if isinstance(data, list):

        return data

    if isinstance(data, dict):

        # 일반적인 데이터 배열 키 자동 탐색
        for key in (
            "records",
            "data",
            "entries",
            "stocks",
            "results"
        ):

            value = data.get(key)

            if isinstance(value, list):
                return value

        # 단일 레코드 객체
        if get_field(data, ALIASES["code"]):
            return [data]

    raise ValueError(
        f"지원하지 않는 JSON 구조: {path}"
    )


# ==========================================
# 레코드 키
# ==========================================

def record_key(row):

    code = normalize_code(
        get_field(row, ALIASES["code"])
    )

    investor = get_field(
        row,
        ALIASES["investor"]
    )

    traded_date = normalize_date(
        get_field(row, ALIASES["date"])
    )

    if not code or not investor or not traded_date:
        return None

    investor = str(investor).strip()

    if not investor:
        return None

    return (
        code,
        investor,
        traded_date
    )


# ==========================================
# 데이터 정규화 및 중복 검사
# ==========================================

def prepare_records(records):

    indexed = {}
    duplicates = []
    invalid = []

    for index, row in enumerate(records):

        if not isinstance(row, dict):

            invalid.append({
                "index": index,
                "reason": "레코드가 객체 형식이 아닙니다."
            })

            continue

        key = record_key(row)

        if key is None:

            invalid.append({
                "index": index,
                "record": row,
                "reason": (
                    "종목코드, 투자자 또는 거래일 확인 실패"
                )
            })

            continue

        quantity = normalize_number(
            get_field(
                row,
                ALIASES["net_quantity"]
            )
        )

        amount = normalize_number(
            get_field(
                row,
                ALIASES["net_amount"]
            )
        )

        if quantity is None or amount is None:

            invalid.append({
                "index": index,
                "record": row,
                "reason": (
                    "순매수 수량 또는 금액 확인 실패"
                )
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

                "key": list(key),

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
# JSON 보고서 저장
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
        temp,
        "w",
        encoding="utf-8"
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
# 메인
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description="투자자 데이터 일치 검증"
    )

    parser.add_argument(
        "--old-file",
        default=str(DEFAULT_OLD_FILE)
    )

    parser.add_argument(
        "--new-file",
        default=str(DEFAULT_NEW_FILE)
    )

    parser.add_argument(
        "--merged-file",
        default=str(DEFAULT_MERGED_FILE)
    )

    parser.add_argument(
        "--skip-merged",
        action="store_true"
    )

    args = parser.parse_args()

    print("=" * 55)
    print(" 투자자 데이터 일치 검증")
    print("=" * 55)

    # ======================================
    # 1. 기존 데이터
    # ======================================

    print("\n[1] 기존 데이터 읽기")

    old_records = load_json_file(
        args.old_file
    )

    print(
        f"기존 데이터: {len(old_records):,}행"
    )

    # ======================================
    # 2. 신규 데이터
    # ======================================

    print("\n[2] 신규 데이터 읽기")

    new_records = load_json_file(
        args.new_file
    )

    print(
        f"신규 데이터: {len(new_records):,}행"
    )

    # ======================================
    # 3. 정규화
    # ======================================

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

    # ======================================
    # 4. 기존 / 신규 비교
    # ======================================

    print("\n[4] 기존 데이터와 신규 데이터 비교")

    result = compare_data(
        old_data,
        new_data
    )

    print(
        f"공통 데이터: {result['common_count']:,}"
    )

    print(
        f"기존 누락: {len(result['missing']):,}"
    )

    print(
        f"신규 추가: {len(result['added']):,}"
    )

    print(
        f"수량·금액 불일치: {len(result['differences']):,}"
    )

    # ======================================
    # 5. 병합 데이터 확인
    # ======================================

    merged_result = None
    merged_duplicates = []
    merged_invalid = []
    merged_missing = []

    if not args.skip_merged:

        print("\n[5] 병합 데이터 검증")

        merged_path = Path(args.merged_file)

        if merged_path.exists():

            merged_records = load_json_file(
                merged_path
            )

            merged_data, merged_duplicates, merged_invalid = (
                prepare_records(merged_records)
            )

            expected_keys = (
                set(old_data) | set(new_data)
            )

            merged_keys = set(merged_data)

            merged_missing = (
                expected_keys - merged_keys
            )

            merged_result = {

                "total_rows": len(merged_records),

                "valid_rows": len(merged_data),

                "expected_rows": len(expected_keys),

                "missing_rows": len(merged_missing),

                "duplicates": len(merged_duplicates),

                "invalid": len(merged_invalid)

            }

            print(
                f"병합 데이터: {len(merged_data):,}행"
            )

            print(
                f"병합 누락: {len(merged_missing):,}행"
            )

        else:

            print(
                f"[주의] 병합 파일 없음: {merged_path}"
            )

    # ======================================
    # 6. 최종 판정
    # ======================================

    # 신규 추가 데이터는 정상으로 인정
    # 기존 데이터 누락과 수량/금액 불일치는 실패

    passed = (

        not old_duplicates

        and not new_duplicates

        and not old_invalid

        and not new_invalid

        and not result["missing"]

        and not result["differences"]

        and not merged_duplicates

        and not merged_invalid

        and not merged_missing

    )

    report = {

        "created_at": now(),

        "old_file": str(args.old_file),

        "new_file": str(args.new_file),

        "merged_file": str(args.merged_file),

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

            "merged_missing": len(merged_missing),

            "merged_duplicates": len(merged_duplicates),

            "merged_invalid": len(merged_invalid)

        },

        "merged_summary": merged_result,

        "missing_records": [
            list(key)
            for key in sorted(result["missing"])
        ],

        "added_records": [
            list(key)
            for key in sorted(result["added"])
        ],

        "differences": result["differences"],

        "old_duplicates": old_duplicates,

        "new_duplicates": new_duplicates,

        "old_invalid": old_invalid,

        "new_invalid": new_invalid,

        "merged_missing": [
            list(key)
            for key in sorted(merged_missing)
        ],

        "merged_duplicates": merged_duplicates,

        "merged_invalid": merged_invalid,

        "result": (
            "PASS" if passed
            else "CHECK_REQUIRED"
        )

    }

    # ======================================
    # 7. 저장
    # ======================================

    report_path = save_report(report)

    print("\n" + "=" * 55)
    print(" 최종 검증 결과")
    print("=" * 55)

    print(
        "기존 중복:",
        len(old_duplicates)
    )

    print(
        "신규 중복:",
        len(new_duplicates)
    )

    print(
        "기존 형식 오류:",
        len(old_invalid)
    )

    print(
        "신규 형식 오류:",
        len(new_invalid)
    )

    print(
        "기존 데이터 누락:",
        len(result["missing"])
    )

    print(
        "수량·금액 불일치:",
        len(result["differences"])
    )

    print(
        "병합 데이터 누락:",
        len(merged_missing)
    )

    print(
        "\n검증 결과:",
        report["result"]
    )

    print(
        "검증 보고서:",
        report_path
    )

    if not passed:

        print(
            "\n검증 실패: 상세 보고서를 확인하세요."
        )

        sys.exit(1)

    print(
        "\n모든 데이터 검증 성공!"
    )


if __name__ == "__main__":

    main()
