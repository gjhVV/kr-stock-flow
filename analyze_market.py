
import json
import os
import math
import pandas as pd
import numpy as np

from analyzer import analyze
from clean_json import clean_json_values


RAW_FILE = "data/merged.json"
PRICE_FILE = "data/price_history.json"
OUTPUT_FILE = "data/ranking.json"

# =====================================
# JSON 저장용 데이터 정리
# =====================================

def clean_values(data):

    if data is None:
        return None

    if data is pd.NA or data is pd.NaT:
        return None

    if isinstance(data, np.ndarray):
        return clean_values(data.tolist())

    if isinstance(data, pd.Series):
        return clean_values(data.tolist())

    if isinstance(data, pd.DataFrame):
        return clean_values(
            data.to_dict(orient="records")
        )

    if isinstance(data, pd.Timestamp):
        if pd.isna(data):
            return None
        return data.strftime("%Y-%m-%d")

    if isinstance(data, dict):
        return {
            str(k): clean_values(v)
            for k, v in data.items()
        }

    if isinstance(data, (list, tuple)):
        return [
            clean_values(v)
            for v in data
        ]

    if isinstance(data, np.bool_):
        return bool(data)

    if isinstance(data, np.integer):
        return int(data)

    if isinstance(data, (float, np.floating)):

        value = float(data)

        if not math.isfinite(value):
            return None

        return value

    if isinstance(data, int):
        return data

    if isinstance(data, float):

        if not math.isfinite(data):
            return None

        return data

    return data


# =====================================
# JSON 읽기
# =====================================

def load_json(path):

    if not os.path.exists(path):
        return []

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError(
            f"JSON 데이터 형식 오류: {path}"
        )

    return data


# =====================================
# 이전 순위 비교
# =====================================

def apply_previous_rank(current, previous):

    previous_map = {}

    for row in previous:

        key = (
            str(row.get("market", "")).upper(),
            str(row.get("investor", "")),
            str(row.get("code", "")).zfill(6)
        )

        previous_map[key] = row

    results = []

    for row in current:

        item = dict(row)

        key = (
            str(item["market"]).upper(),
            str(item["investor"]),
            str(item["code"]).zfill(6)
        )

        old = previous_map.get(key)

        if old is None:

            item["previous_rank"] = None
            item["is_new_entry"] = (
                int(item.get("days", 0)) <= 3
            )

        else:

            old_rank = old.get("rank")

            item["previous_rank"] = (
                int(old_rank)
                if old_rank is not None
                else None
            )

            item["is_new_entry"] = (
                int(item.get("days", 0)) <= 3
            )

        results.append(item)

    return results


# =====================================
# 주가 차트 데이터 연결
# =====================================

def attach_price_history(records):

    price_data = load_json(PRICE_FILE)

    if not price_data:
        print("주가 차트 데이터가 없습니다.")
        return records

    history_map = {}

    for row in price_data:

        code = str(row.get("code", "")).zfill(6)
        market = str(row.get("market", "")).upper()

        key = (market, code)

        history_map.setdefault(key, []).append({
            "date": str(row.get("date", "")),
            "close": row.get("close")
        })

    for key in history_map:

        history_map[key] = sorted(
            history_map[key],
            key=lambda x: x["date"]
        )[-23:]

    for row in records:

        key = (
            str(row.get("market", "")).upper(),
            str(row.get("code", "")).zfill(6)
        )

        row["price_history"] = history_map.get(
            key,
            []
        )

    return records


# =====================================
# 이전 결과 읽기
# =====================================

def load_previous():

    if not os.path.exists(OUTPUT_FILE):
        return []

    return load_json(OUTPUT_FILE)


# =====================================
# 메인 분석
# =====================================

def main():

    print("========== 시장 분석 시작 ==========")

    os.makedirs("data", exist_ok=True)

    # 1. 원본 데이터
    records = load_json(RAW_FILE)

    if not records:
        raise RuntimeError(
            "통합 데이터가 없습니다. 먼저 merge_data.py를 실행하세요."
        )

    print(f"원본 데이터: {len(records)}행")

    # 2. 이전 결과
    previous = load_previous()

    print(f"이전 랭킹: {len(previous)}행")

    # 3. 분석
    result = analyze(records)

    if result is None or result.empty:
        raise RuntimeError(
            "분석 결과가 없습니다."
        )

    current = result.to_dict(
        orient="records"
    )

    # 4. 이전 순위 비교 및 신규 판정
    current = apply_previous_rank(
        current,
        previous
    )

    # 5. 주가 차트 연결
    current = attach_price_history(
        current
    )

    # 6. JSON 정리
    current = clean_values(current)

    # 7. 저장
    temp_file = OUTPUT_FILE + ".tmp"

    with open(
        temp_file,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            current,
            f,
            ensure_ascii=False,
            allow_nan=False,
            indent=2
        )

    os.replace(
        temp_file,
        OUTPUT_FILE
    )

    # 8. 결과
    new_count = sum(
        1 for row in current
        if row.get("is_new_entry") is True
    )

    existing_count = len(current) - new_count

    print("\n========== 분석 완료 ==========")

    print(f"전체 결과: {len(current)}행")
    print(f"신규 편입: {new_count}행")
    print(f"기존 편입: {existing_count}행")

    print(f"저장 파일: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
