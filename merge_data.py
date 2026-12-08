
import json
import os
import math
import re

from datetime import date
from collections import Counter


# ==========================================
# 설정
# ==========================================

RAW_DIR = "data/raw"
OUTPUT_DIR = "data"

OUTPUT_FILE = os.path.join(
    OUTPUT_DIR,
    "merged.json"
)

MARKETS = ("kospi", "kosdaq")

TOTAL_SHARDS = 9

# 최신 거래일 검증
EXPECTED_LATEST_DATE = "2026-12-08"


# ==========================================
# 종목 코드 정규화
# ==========================================

def normalize_code(value):

    code = str(value or "").strip().upper()

    if not re.fullmatch(r"[0-9A-Z]{6}", code):
        return None

    if code == "000000":
        return None

    return code


# ==========================================
# 숫자 검증
# ==========================================

def normalize_number(value):

    if value is None:
        return None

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
# 개별 데이터 검증
# ==========================================

def validate_record(row, market):

    if not isinstance(row, dict):
        return None

    record = dict(row)

    # 시장 검증
    record["market"] = str(
        record.get("market") or market
    ).strip().upper()

    if record["market"] != market.upper():
        return None

    # 종목 코드 검증
    code = normalize_code(
        record.get("code")
    )

    if code is None:
        return None

    record["code"] = code

    # 필수 항목
    required = [
        "date",
        "name",
        "investor",
        "net_quantity",
        "close",
        "net_amount"
    ]

    for field in required:

        if record.get(field) is None:
            return None

    # 날짜 검증
    try:

        record["date"] = date.fromisoformat(
            str(record["date"])[:10]
        ).isoformat()

    except (ValueError, TypeError):

        return None

    # 숫자 검증
    numeric_fields = [
        "net_quantity",
        "close",
        "net_amount",
        "change",
        "change_rate"
    ]

    for field in numeric_fields:

        value = record.get(field)

        if value is None:
            continue

        number = normalize_number(value)

        if number is None:
            return None

        record[field] = number

    if record["close"] <= 0:
        return None

    # 이름 및 투자자 검증
    record["name"] = str(
        record["name"]
    ).strip()

    record["investor"] = str(
        record["investor"]
    ).strip()

    if not record["name"]:
        return None

    if not record["investor"]:
        return None

    return record


# ==========================================
# 파일 읽기
# ==========================================

def load_shard(path, market):

    if not os.path.exists(path):

        raise FileNotFoundError(
            f"수집 파일 누락: {path}"
        )

    with open(
        path,
        "r",
        encoding="utf-8"
    ) as f:

        records = json.load(f)

    if not isinstance(records, list):

        raise ValueError(
            f"잘못된 파일 형식: {path}"
        )

    valid_records = []
    invalid_count = 0

    for row in records:

        validated = validate_record(
            row,
            market
        )

        if validated is None:

            invalid_count += 1

        else:

            valid_records.append(validated)

    print(
        f"[완료] {path}: "
        f"전체 {len(records):,}행 / "
        f"정상 {len(valid_records):,}행 / "
        f"제외 {invalid_count:,}행",
        flush=True
    )

    return valid_records


# ==========================================
# 안전한 JSON 저장
# ==========================================

def save_json(path, data):

    os.makedirs(
        os.path.dirname(path),
        exist_ok=True
    )

    temp = path + ".tmp"

    try:

        with open(
            temp,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                data,
                f,
                ensure_ascii=False,
                allow_nan=False,
                indent=2
            )

            f.flush()
            os.fsync(f.fileno())

        os.replace(
            temp,
            path
        )

    finally:

        if os.path.exists(temp):
            os.remove(temp)


# ==========================================
# 저장 데이터 검증
# ==========================================

def verify_saved_file(path, expected_count):

    with open(
        path,
        "r",
        encoding="utf-8"
    ) as f:

        saved = json.load(f)

    if not isinstance(saved, list):

        raise RuntimeError(
            "저장 JSON 형식 오류"
        )

    if len(saved) != expected_count:

        raise RuntimeError(
            "저장 데이터 개수 불일치"
        )

    for row in saved:

        if validate_record(
            row,
            row.get("market", "")
        ) is None:

            raise RuntimeError(
                "저장된 데이터 검증 실패"
            )

    return saved


# ==========================================
# 메인
# ==========================================

def main():

    os.makedirs(
        OUTPUT_DIR,
        exist_ok=True
    )

    all_records = []

    total_files = (
        len(MARKETS) * TOTAL_SHARDS
    )

    print("=" * 55)
    print("데이터 병합 시작")
    print("=" * 55)

    # ======================================
    # 1. 18개 파일 읽기
    # ======================================

    for market in MARKETS:

        for shard in range(TOTAL_SHARDS):

            path = os.path.join(
                RAW_DIR,
                f"{market}_{shard}.json"
            )

            records = load_shard(
                path,
                market
            )

            all_records.extend(records)

    # ======================================
    # 2. 중복 제거
    # ======================================

    unique = {}

    for row in all_records:

        key = (
            row["market"],
            row["code"],
            row["investor"],
            row["date"]
        )

        unique[key] = row

    merged = list(
        unique.values()
    )

    # ======================================
    # 3. 정렬
    # ======================================

    merged.sort(
        key=lambda x: (
            x["market"],
            x["investor"],
            x["code"],
            x["date"]
        )
    )

    if not merged:

        raise RuntimeError(
            "병합 결과가 비어 있습니다."
        )

    # ======================================
    # 4. 최신 거래일 검증
    # ======================================

    dates = sorted({
        row["date"]
        for row in merged
    })

    latest_date = dates[-1]

    print("\n========== 날짜 확인 ==========")

    print(f"최초 거래일: {dates[0]}")
    print(f"최신 거래일: {latest_date}")

    if latest_date < EXPECTED_LATEST_DATE:

        raise RuntimeError(
            f"최신 거래일이 기대 날짜보다 이전입니다. "
            f"기대: {EXPECTED_LATEST_DATE}, "
            f"실제: {latest_date}. "
            "기존 merged.json은 유지합니다."
        )

    if latest_date > EXPECTED_LATEST_DATE:

        print(
            "[안내] 기대 날짜 이후 데이터가 확인되었습니다."
        )

    # ======================================
    # 5. 날짜별 데이터 확인
    # ======================================

    date_counts = Counter(
        row["date"]
        for row in merged
    )

    print("\n========== 날짜별 데이터 ==========")

    for traded_date in sorted(date_counts):

        print(
            f"{traded_date}: "
            f"{date_counts[traded_date]:,}행"
        )

    # ======================================
    # 6. 12월 8일 데이터 확인
    # ======================================

    target_records = [
        row
        for row in merged
        if row["date"] == EXPECTED_LATEST_DATE
    ]

    if not target_records:

        raise RuntimeError(
            "12월 8일 데이터가 없습니다."
        )

    print(
        f"\n12월 8일 데이터: "
        f"{len(target_records):,}행"
    )

    # ======================================
    # 7. 안전한 JSON 저장
    # ======================================

    save_json(
        OUTPUT_FILE,
        merged
    )

    # ======================================
    # 8. 저장 결과 검증
    # ======================================

    saved = verify_saved_file(
        OUTPUT_FILE,
        len(merged)
    )

    saved_latest_date = max(
        row["date"]
        for row in saved
    )

    if saved_latest_date != latest_date:

        raise RuntimeError(
            "저장 후 최신 거래일 불일치"
        )

    # ======================================
    # 9. 결과 출력
    # ======================================

    print("\n" + "=" * 55)
    print("병합 결과")
    print("=" * 55)

    print(f"처리 파일: {total_files}개")

    print(
        f"전체 정상 수집 행: "
        f"{len(all_records):,}"
    )

    print(
        f"중복 제거 후: "
        f"{len(merged):,}"
    )

    print(
        f"중복 제거 행: "
        f"{len(all_records) - len(merged):,}"
    )

    print(
        f"최신 거래일: "
        f"{saved_latest_date}"
    )

    print(
        f"12월 8일 데이터: "
        f"{len(target_records):,}행"
    )

    print(
        f"저장 파일: {OUTPUT_FILE}"
    )

    print("저장 검증: 성공")
    print("병합 작업 완료!")

    print("=" * 55)


if __name__ == "__main__":
    main()
