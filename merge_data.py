
import json
import os
import math
from datetime import date

RAW_DIR = "data/raw"
OUTPUT_DIR = "data"
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "merged.json")

MARKETS = ("kospi", "kosdaq")
TOTAL_SHARDS = 9


def normalize_code(value):
    code = str(value or "").strip().zfill(6)

    if not code.isdigit() or code == "000000":
        return None

    return code


def validate_record(row, market):
    if not isinstance(row, dict):
        return None

    record = dict(row)

    # 시장 통일
    record["market"] = str(
        record.get("market") or market
    ).strip().upper()

    if record["market"] != market.upper():
        return None

    # 종목 코드 통일
    code = normalize_code(record.get("code"))

    if code is None:
        return None

    record["code"] = code

    # 필수 항목 확인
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

    # 날짜 확인
    try:
        record["date"] = date.fromisoformat(
            str(record["date"])[:10]
        ).isoformat()
    except (ValueError, TypeError):
        return None

    # 숫자 확인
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

        try:
            number = float(
                str(value).replace(",", "")
            )

            if not math.isfinite(number):
                return None

            record[field] = number

        except (ValueError, TypeError):
            return None

    if record["close"] <= 0:
        return None

    record["name"] = str(record["name"]).strip()
    record["investor"] = str(
        record["investor"]
    ).strip()

    if not record["name"] or not record["investor"]:
        return None

    return record


def load_shard(path, market):
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"수집 파일 누락: {path}"
        )

    with open(path, "r", encoding="utf-8") as f:
        records = json.load(f)

    if not isinstance(records, list):
        raise ValueError(
            f"잘못된 파일 형식: {path}"
        )

    valid_records = []
    invalid_count = 0

    for row in records:
        validated = validate_record(row, market)

        if validated is None:
            invalid_count += 1
            continue

        valid_records.append(validated)

    print(
        f"[완료] {path}: "
        f"전체 {len(records):,}행 / "
        f"정상 {len(valid_records):,}행 / "
        f"제외 {invalid_count:,}행",
        flush=True
    )

    return valid_records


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

        os.replace(temp, path)

    finally:
        if os.path.exists(temp):
            os.remove(temp)


def main():

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    all_records = []

    total_files = len(MARKETS) * TOTAL_SHARDS

    print("========== 데이터 병합 시작 ==========")

    # 1. 데이터 수집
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

    # 2. 중복 제거
    unique = {}

    for row in all_records:

        key = (
            row["market"],
            row["code"],
            row["investor"],
            row["date"]
        )

        # 동일 키가 존재하면 마지막 데이터 사용
        unique[key] = row

    merged = list(unique.values())

    # 3. 정렬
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
            "병합 결과가 비어 있습니다. "
            "수집 파일과 데이터 형식을 확인하세요."
        )

    # 4. JSON 저장
    save_json(
        OUTPUT_FILE,
        merged
    )

    # 5. 저장 결과 검증
    with open(
        OUTPUT_FILE,
        "r",
        encoding="utf-8"
    ) as f:
        saved = json.load(f)

    if not isinstance(saved, list):
        raise RuntimeError(
            "저장된 JSON 형식이 올바르지 않습니다."
        )

    if len(saved) != len(merged):
        raise RuntimeError(
            "저장 데이터 개수가 일치하지 않습니다."
        )

    # 6. 결과 출력
    print("\n========== 병합 결과 ==========")

    print(f"처리 파일: {total_files}개")
    print(f"전체 정상 수집 행: {len(all_records):,}")
    print(f"중복 제거 후: {len(merged):,}")
    print(
        f"중복 제거 행: "
        f"{len(all_records) - len(merged):,}"
    )

    print(f"저장 파일: {OUTPUT_FILE}")
    print("저장 검증: 성공")
    print("병합 작업 완료!")


if __name__ == "__main__":
    main()
