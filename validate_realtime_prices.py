
import json
import math
import re
import sys

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import Counter


# ==========================================
# 기본 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

DATA_DIR = BASE_DIR / "data"

RANKING_FILE = DATA_DIR / "ranking.json"

PRICE_FILE = DATA_DIR / "realtime_prices.json"

FAILURE_FILE = DATA_DIR / "realtime_price_failures.json"

REPORT_DIR = DATA_DIR / "realtime_validation"

REPORT_FILE = REPORT_DIR / "realtime_validation_report.json"

KST = ZoneInfo("Asia/Seoul")

REQUIRED_FIELDS = (
    "code",
    "name",
    "price",
    "previous_close",
    "change",
    "change_rate",
    "fetched_at",
)

# 가격 차이 허용 오차
PRICE_TOLERANCE = 0

# 등락률 허용 오차
RATE_TOLERANCE = 0.02


# ==========================================
# 시간
# ==========================================

def now_korea():
    return datetime.now(KST).isoformat(
        timespec="seconds"
    )


# ==========================================
# JSON 로드
# ==========================================

def load_json(path):

    if not path.exists():
        raise FileNotFoundError(
            f"파일이 없습니다: {path}"
        )

    with open(
        path,
        "r",
        encoding="utf-8"
    ) as f:

        return json.load(f)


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
        code = code.zfill(6)

    if not re.fullmatch(r"[0-9A-Z]{6}", code):
        return None

    return code


# ==========================================
# 숫자 변환
# ==========================================

def number(value):

    try:

        result = float(
            str(value).replace(",", "").strip()
        )

        if not math.isfinite(result):
            return None

        return result

    except (TypeError, ValueError):
        return None


# ==========================================
# ranking.json 종목코드 추출
# ==========================================

def extract_ranking_codes():

    data = load_json(RANKING_FILE)

    if not isinstance(data, list):
        raise ValueError(
            "ranking.json 최상위 구조가 리스트가 아닙니다."
        )

    codes = set()

    invalid = []

    def scan(value):

        if isinstance(value, list):

            for item in value:
                scan(item)

        elif isinstance(value, dict):

            for key in (
                "code",
                "stockCode",
                "itemCode",
                "item_code"
            ):

                raw = value.get(key)

                if raw is not None:

                    code = normalize_code(raw)

                    if code:
                        codes.add(code)
                    else:
                        invalid.append(str(raw))

            for child in value.values():

                if isinstance(child, (dict, list)):
                    scan(child)

    scan(data)

    if not codes:
        raise ValueError(
            "ranking.json에서 종목코드를 찾지 못했습니다."
        )

    return codes, invalid


# ==========================================
# 가격 데이터 구조 확인
# ==========================================

def load_price_data():

    data = load_json(PRICE_FILE)

    if not isinstance(data, dict):
        raise ValueError(
            "realtime_prices.json 구조가 객체가 아닙니다."
        )

    stocks = data.get("stocks")

    if not isinstance(stocks, list):
        raise ValueError(
            "stocks 항목이 리스트가 아닙니다."
        )

    return data, stocks


# ==========================================
# 수집 실패 데이터 확인
# ==========================================

def load_failures():

    if not FAILURE_FILE.exists():
        return []

    data = load_json(FAILURE_FILE)

    if not isinstance(data, dict):
        return []

    failures = data.get("failures", [])

    if not isinstance(failures, list):
        return []

    return failures


# ==========================================
# 개별 종목 검증
# ==========================================

def validate_stock(row, index):

    errors = []

    if not isinstance(row, dict):

        return {
            "index": index,
            "code": None,
            "errors": ["데이터 항목이 객체가 아닙니다."]
        }

    code = normalize_code(row.get("code"))

    if not code:
        errors.append("종목코드 형식 오류")

    for field in REQUIRED_FIELDS:

        if row.get(field) is None:
            errors.append(
                f"필수 필드 누락: {field}"
            )

    price = number(row.get("price"))

    previous_close = number(
        row.get("previous_close")
    )

    change = number(row.get("change"))

    change_rate = number(
        row.get("change_rate")
    )

    # 현재가 확인

    if price is None:
        errors.append("현재가 숫자 형식 오류")

    elif price <= 0:
        errors.append("현재가가 0 이하")

    # 전일 종가 확인

    if previous_close is None:
        errors.append("전일 종가 숫자 형식 오류")

    elif previous_close <= 0:
        errors.append("전일 종가가 0 이하")

    # 등락 확인

    if change is None:
        errors.append("등락 숫자 형식 오류")

    elif price is not None and previous_close is not None:

        expected_change = price - previous_close

        if abs(change - expected_change) > PRICE_TOLERANCE:
            errors.append("등락 계산 불일치")

    # 등락률 확인

    if change_rate is None:
        errors.append("등락률 숫자 형식 오류")

    elif (
        price is not None
        and previous_close is not None
        and previous_close > 0
    ):

        expected_rate = (
            (price - previous_close)
            / previous_close
            * 100
        )

        if abs(change_rate - expected_rate) > RATE_TOLERANCE:
            errors.append("등락률 계산 불일치")

    # 수집 시간 확인

    fetched_at = row.get("fetched_at")

    if fetched_at:

        try:
            datetime.fromisoformat(
                str(fetched_at).replace("Z", "+00:00")
            )

        except ValueError:
            errors.append("수집 시간 형식 오류")

    return {
        "index": index,
        "code": code,
        "name": row.get("name"),
        "errors": errors
    }


# ==========================================
# 전체 데이터 검증
# ==========================================

def validate_all():

    print("=" * 55)
    print("실시간 주가 데이터 품질 검증")
    print("=" * 55)

    print("\n[1] ranking.json 분석")

    ranking_codes, invalid_ranking_codes = (
        extract_ranking_codes()
    )

    print(
        f"기준 종목 수: {len(ranking_codes):,}"
    )

    print("\n[2] 실시간 주가 데이터 로드")

    price_data, stocks = load_price_data()

    print(
        f"수집 종목 수: {len(stocks):,}"
    )

    print("\n[3] 종목별 데이터 검증")

    valid_rows = []

    invalid_rows = []

    price_codes = []

    for index, row in enumerate(stocks):

        result = validate_stock(row, index)

        code = result["code"]

        if code:
            price_codes.append(code)

        if result["errors"]:
            invalid_rows.append(result)
        else:
            valid_rows.append(result)

    print(
        f"정상 데이터: {len(valid_rows):,}"
    )

    print(
        f"오류 데이터: {len(invalid_rows):,}"
    )

    print("\n[4] 중복 종목 확인")

    code_counts = Counter(price_codes)

    duplicates = {
        code: count
        for code, count in code_counts.items()
        if count > 1
    }

    print(
        f"중복 종목: {len(duplicates):,}"
    )

    print("\n[5] 누락 종목 확인")

    price_code_set = set(price_codes)

    missing_codes = sorted(
        ranking_codes - price_code_set
    )

    extra_codes = sorted(
        price_code_set - ranking_codes
    )

    print(
        f"누락 종목: {len(missing_codes):,}"
    )

    print(
        f"기준 외 종목: {len(extra_codes):,}"
    )

    print("\n[6] 실패 파일 확인")

    failures = load_failures()

    failure_codes = sorted({
        normalize_code(item.get("code"))
        for item in failures
        if isinstance(item, dict)
        and normalize_code(item.get("code"))
    })

    print(
        f"실패 기록: {len(failures):,}"
    )

    # ======================================
    # 전체 검증 결과
    # ======================================

    total = len(ranking_codes)

    success = len(price_code_set & ranking_codes)

    coverage = (
        success / total * 100
        if total else 0
    )

    metadata_errors = []

    declared_total = price_data.get("total")
    declared_success = price_data.get("success")
    declared_failed = price_data.get("failed")

    if declared_total != len(ranking_codes):
        metadata_errors.append(
            "total 값과 ranking 종목 수 불일치"
        )

    if declared_success != len(stocks):
        metadata_errors.append(
            "success 값과 실제 저장 종목 수 불일치"
        )

    if declared_failed != len(failures):
        metadata_errors.append(
            "failed 값과 실패 파일 종목 수 불일치"
        )

    passed = (
        not invalid_rows
        and not duplicates
        and not missing_codes
        and not extra_codes
        and not invalid_ranking_codes
        and not metadata_errors
        and not failures
    )

    # ======================================
    # 보고서
    # ======================================

    report = {

        "created_at": now_korea(),

        "result": (
            "PASS"
            if passed
            else "CHECK_REQUIRED"
        ),

        "summary": {

            "ranking_total": total,

            "price_total": len(stocks),

            "valid_rows": len(valid_rows),

            "invalid_rows": len(invalid_rows),

            "duplicate_codes": len(duplicates),

            "missing_codes": len(missing_codes),

            "extra_codes": len(extra_codes),

            "failure_records": len(failures),

            "coverage_rate": round(
                coverage,
                2
            )

        },

        "source": {

            "price_updated_at": price_data.get(
                "updated_at"
            ),

            "price_elapsed_seconds": price_data.get(
                "elapsed_seconds"
            )

        },

        "invalid_rows": invalid_rows,

        "duplicate_codes": duplicates,

        "missing_codes": missing_codes,

        "extra_codes": extra_codes,

        "invalid_ranking_codes": invalid_ranking_codes,

        "failure_records": failures,

        "metadata_errors": metadata_errors

    }

    # ======================================
    # 보고서 저장
    # ======================================

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    temp_path = REPORT_FILE.with_suffix(".tmp")

    with open(
        temp_path,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            report,
            f,
            ensure_ascii=False,
            indent=2
        )

    temp_path.replace(REPORT_FILE)

    # ======================================
    # 최종 출력
    # ======================================

    print("\n" + "=" * 55)
    print("실시간 주가 검증 결과")
    print("=" * 55)

    print(f"기준 종목: {total:,}")
    print(f"수집 종목: {len(stocks):,}")
    print(f"정상 행: {len(valid_rows):,}")
    print(f"오류 행: {len(invalid_rows):,}")
    print(f"중복 종목: {len(duplicates):,}")
    print(f"누락 종목: {len(missing_codes):,}")
    print(f"기준 외 종목: {len(extra_codes):,}")
    print(f"실패 기록: {len(failures):,}")

    print(
        f"수집 커버리지: {coverage:.2f}%"
    )

    print(
        f"\n검증 결과: {report['result']}"
    )

    print(
        f"보고서 저장: {REPORT_FILE}"
    )

    if not passed:
        print("\n검증 오류가 있습니다.")
        return False

    print("\n모든 검증 통과")
    return True


# ==========================================
# 실행
# ==========================================

def main():

    try:

        passed = validate_all()

        if not passed:
            sys.exit(1)

    except Exception as e:

        print(
            f"\n검증 실행 오류: {e}"
        )

        sys.exit(1)


if __name__ == "__main__":
    main()

