
import json
import os
import math
import pandas as pd
import numpy as np

from analyzer import analyze


# =====================================
# 파일 경로
# =====================================

RAW_FILE = "data/merged.json"
PRICE_FILE = "data/prices.json"
OUTPUT_FILE = "data/ranking.json"


# =====================================
# JSON 데이터 정리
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

def load_json(path, default=None):

    if default is None:
        default = []

    if not os.path.exists(path):
        return default

    with open(
        path,
        "r",
        encoding="utf-8"
    ) as f:

        data = json.load(f)

    return data


# =====================================
# JSON 안전 저장
# =====================================

def save_json(path, data):

    os.makedirs(
        os.path.dirname(path) or ".",
        exist_ok=True
    )

    data = clean_values(data)

    temp_file = path + ".tmp"

    try:

        with open(
            temp_file,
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
            temp_file,
            path
        )

    finally:

        if os.path.exists(temp_file):
            os.remove(temp_file)


# =====================================
# 종목 코드 정규화
# =====================================

def normalize_code(code):

    code = str(code or "").strip()

    if code.endswith(".0"):
        code = code[:-2]

    return code.zfill(6)


# =====================================
# 이전 순위 비교
# =====================================

def apply_previous_rank(current, previous):

    previous_map = {}

    for row in previous:

        if not isinstance(row, dict):
            continue

        key = (
            str(row.get("market", "")).upper(),
            str(row.get("investor", "")),
            normalize_code(row.get("code"))
        )

        previous_map[key] = row

    results = []

    for row in current:

        item = dict(row)

        key = (
            str(item["market"]).upper(),
            str(item["investor"]),
            normalize_code(item["code"])
        )

        old = previous_map.get(key)

        if old is None:

            item["previous_rank"] = None
            item["rank_change"] = None
            item["rank_status"] = "NEW"

            # 기존 연속 순매수 일수 기준 유지
            item["is_new_entry"] = (
                int(item.get("days", 0)) <= 3
            )

        else:

            old_rank = old.get("rank")

            try:
                old_rank = int(old_rank)
            except (ValueError, TypeError):
                old_rank = None

            item["previous_rank"] = old_rank

            current_rank = int(
                item.get("rank", 0)
            )

            if old_rank is None:

                item["rank_change"] = None
                item["rank_status"] = "NEW"

            else:

                # 양수: 순위 상승
                # 음수: 순위 하락
                # 0: 순위 유지
                item["rank_change"] = (
                    old_rank - current_rank
                )

                if current_rank < old_rank:
                    item["rank_status"] = "UP"

                elif current_rank > old_rank:
                    item["rank_status"] = "DOWN"

                else:
                    item["rank_status"] = "SAME"

            # 전날 랭킹에 없으면 신규 편입
            item["is_new_entry"] = False

        results.append(item)

    return results


# =====================================
# 주가 데이터 연결
# =====================================

def attach_price_history(records):

    price_data = load_json(
        PRICE_FILE,
        {}
    )

    if not isinstance(price_data, dict):

        print(
            "[주의] prices.json 형식 오류"
        )

        return records

    stocks = price_data.get(
        "stocks",
        {}
    )

    if not isinstance(stocks, dict):
        stocks = {}

    linked = 0

    for row in records:

        market = str(
            row.get("market", "")
        ).upper()

        code = normalize_code(
            row.get("code")
        )

        key = f"{market}_{code}"

        stock = stocks.get(
            key,
            {}
        )

        if not isinstance(stock, dict):
            stock = {}

        prices = stock.get(
            "prices",
            []
        )

        if not isinstance(prices, list):
            prices = []

        history_map = {}

        for item in prices:

            if not isinstance(item, dict):
                continue

            traded_date = str(
                item.get("date", "")
            )[:10]

            try:
                close = float(
                    item.get("close")
                )
            except (ValueError, TypeError):
                continue

            if (
                not traded_date
                or not math.isfinite(close)
                or close <= 0
            ):
                continue

            history_map[traded_date] = {
                "date": traded_date,
                "close": close
            }

        history = sorted(
            history_map.values(),
            key=lambda x: x["date"]
        )[-23:]

        row["price_history"] = history

        if history:
            linked += 1

    print(
        f"주가 차트 연결: {linked}/{len(records)}"
    )

    return records


# =====================================
# 이전 랭킹 읽기
# =====================================

def load_previous():

    if not os.path.exists(OUTPUT_FILE):
        return []

    previous = load_json(
        OUTPUT_FILE,
        []
    )

    if not isinstance(previous, list):

        raise ValueError(
            "이전 ranking.json 형식 오류"
        )

    return previous


# =====================================
# 메인 분석
# =====================================

def main():

    print("\n================================")
    print("       시장 분석 시작")
    print("================================\n")

    os.makedirs(
        "data",
        exist_ok=True
    )

    # 1. 원본 데이터

    records = load_json(
        RAW_FILE,
        []
    )

    if not isinstance(records, list) or not records:

        raise RuntimeError(
            "merged.json이 없거나 비어 있습니다. "
            "먼저 merge_data.py를 실행하세요."
        )

    print(
        f"원본 데이터: {len(records):,}행"
    )

    # 2. 이전 랭킹

    previous = load_previous()

    print(
        f"이전 랭킹: {len(previous):,}행"
    )

    # 3. 투자자 분석

    result = analyze(records)

    if result is None or result.empty:

        raise RuntimeError(
            "분석 결과가 없습니다. "
            "analyzer.py의 분석 조건과 원본 데이터를 확인하세요."
        )

    current = result.to_dict(
        orient="records"
    )

    print(
        f"분석 결과: {len(current):,}행"
    )

    # 4. 이전 순위 비교

    current = apply_previous_rank(
        current,
        previous
    )

    # 5. 주가 데이터 연결

    current = attach_price_history(
        current
    )

    # 6. JSON 안전 저장

    save_json(
        OUTPUT_FILE,
        current
    )

    # 7. 결과 집계

    new_count = sum(
        1
        for row in current
        if row.get("is_new_entry") is True
    )

    existing_count = (
        len(current) - new_count
    )

    up_count = sum(
        1
        for row in current
        if row.get("rank_status") == "UP"
    )

    down_count = sum(
        1
        for row in current
        if row.get("rank_status") == "DOWN"
    )

    same_count = sum(
        1
        for row in current
        if row.get("rank_status") == "SAME"
    )

    print("\n================================")
    print("           분석 완료")
    print("================================")

    print(
        f"전체 결과: {len(current):,}행"
    )

    print(
        f"신규 편입: {new_count:,}행"
    )

    print(
        f"기존 편입: {existing_count:,}행"
    )

    print(
        f"순위 상승: {up_count:,}행"
    )

    print(
        f"순위 하락: {down_count:,}행"
    )

    print(
        f"순위 유지: {same_count:,}행"
    )

    print(
        f"저장 파일: {OUTPUT_FILE}"
    )


# =====================================
# 실행
# =====================================

if __name__ == "__main__":

    try:

        main()

    except Exception as e:

        print(
            f"\n[분석 오류] {e}",
            flush=True
        )

        raise
