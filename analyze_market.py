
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

PREVIOUS_FILE = "data/previous_ranking.json"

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

def load_json(path, default=None):

    if default is None:
        default = []

    if not os.path.exists(path):
        return default

    try:

        with open(
            path,
            "r",
            encoding="utf-8"
        ) as f:

            data = json.load(f)

    except (json.JSONDecodeError, OSError) as e:

        raise RuntimeError(
            f"JSON 읽기 실패: {path} - {e}"
        )

    if not isinstance(data, type(default)):

        raise ValueError(
            f"JSON 데이터 형식 오류: {path}"
        )

    return data


# =====================================
# JSON 안전 저장
# =====================================

def save_json(path, data):

    directory = os.path.dirname(path)

    if directory:
        os.makedirs(directory, exist_ok=True)

    temp_file = path + ".tmp"

    try:

        with open(
            temp_file,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                clean_values(data),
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

    code = str(code or "").strip().zfill(6)

    if not code.isdigit() or code == "000000":

        raise ValueError(
            f"잘못된 종목 코드: {code}"
        )

    return code


# =====================================
# 종목 저장 키
# =====================================

def storage_key(market, code):

    return (
        str(market).strip().upper(),
        normalize_code(code)
    )


# =====================================
# 이전 랭킹 비교
# =====================================

def apply_previous_rank(current, previous):

    previous_map = {}

    for row in previous:

        if not isinstance(row, dict):
            continue

        try:

            key = (
                str(row.get("market", "")).upper(),
                str(row.get("investor", "")),
                normalize_code(row.get("code"))
            )

        except ValueError:
            continue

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

        else:

            old_rank = old.get("rank")

            try:

                item["previous_rank"] = (
                    int(old_rank)
                    if old_rank is not None
                    else None
                )

            except (ValueError, TypeError):

                item["previous_rank"] = None

        # 정확히 3일이면 신규
        # 4일 이상이면 기존

        days = int(item.get("days", 0))

        item["is_new_entry"] = (
            days == 3
        )

        results.append(item)

    return results


# =====================================
# 주가 차트 데이터 연결
# =====================================

def attach_price_history(records):

    price_data = load_json(
        PRICE_FILE,
        {}
    )

    stocks = price_data.get(
        "stocks",
        {}
    )

    if not isinstance(stocks, dict):

        raise ValueError(
            "prices.json stocks 형식 오류"
        )

    history_map = {}

    for key, stock in stocks.items():

        if not isinstance(stock, dict):
            continue

        try:

            market = str(
                stock.get("market", "")
            ).upper()

            code = normalize_code(
                stock.get("code")
            )

            storage = storage_key(
                market,
                code
            )

        except ValueError:
            continue

        prices = stock.get(
            "prices",
            []
        )

        if not isinstance(prices, list):
            continue

        normalized = {}

        for item in prices:

            if not isinstance(item, dict):
                continue

            date_string = str(
                item.get("date", "")
            )[:10]

            try:

                pd.to_datetime(
                    date_string,
                    format="%Y-%m-%d",
                    errors="raise"
                )

                close = float(
                    item.get("close")
                )

                if not math.isfinite(close) or close <= 0:
                    continue

            except (ValueError, TypeError):
                continue

            normalized[date_string] = {

                "date": date_string,

                "close": close

            }

        history_map[storage] = sorted(
            normalized.values(),
            key=lambda x: x["date"]
        )[-23:]

    linked = 0

    for row in records:

        try:

            key = storage_key(
                row.get("market"),
                row.get("code")
            )

        except ValueError:

            row["price_history"] = []
            continue

        history = history_map.get(
            key,
            []
        )

        row["price_history"] = history

        if len(history) >= 2:
            linked += 1

    return records, linked


# =====================================
# 신규 / 기존 판정 검증
# =====================================

def validate_entry_status(records):

    for row in records:

        days = int(
            row.get("days", 0)
        )

        expected = (
            days == 3
        )

        actual = row.get(
            "is_new_entry"
        )

        if actual is not expected:

            raise RuntimeError(
                f"편입 구분 오류: "
                f"{row.get('name')} "
                f"({row.get('code')}) "
                f"연속 {days}일"
            )

        if days < 3:

            raise RuntimeError(
                f"3일 미만 종목이 분석 결과에 포함됨: "
                f"{row.get('name')}"
            )


# =====================================
# 메인 분석
# =====================================

def main():

    print("\n================================")
    print("       국내 투자자 시장 분석")
    print("================================\n")

    os.makedirs(
        "data",
        exist_ok=True
    )

    # ---------------------------------
    # 1. 원본 데이터 불러오기
    # ---------------------------------

    records = load_json(
        RAW_FILE,
        []
    )

    if not records:

        raise RuntimeError(
            "통합 데이터가 없습니다. "
            "먼저 merge_data.py를 실행하세요."
        )

    print(
        f"원본 데이터: {len(records):,}행"
    )

    # ---------------------------------
    # 2. 이전 랭킹 불러오기
    # ---------------------------------

    previous = load_json(
        PREVIOUS_FILE,
        []
    )

    print(
        f"이전 랭킹: {len(previous):,}행"
    )

    # ---------------------------------
    # 3. 투자자 분석
    # ---------------------------------

    result = analyze(records)

    if result is None or result.empty:

        raise RuntimeError(
            "분석 결과가 없습니다."
        )

    current = result.to_dict(
        orient="records"
    )

    print(
        f"분석 결과: {len(current):,}행"
    )

    # ---------------------------------
    # 4. 이전 순위 비교
    # ---------------------------------

    current = apply_previous_rank(
        current,
        previous
    )

    # ---------------------------------
    # 5. 신규 / 기존 판정
    # ---------------------------------

    new_count = sum(
        1 for row in current
        if row.get("is_new_entry") is True
    )

    existing_count = (
        len(current) - new_count
    )

    print("\n========== 편입 구분 ==========")

    print(
        f"신규 편입 (정확히 3일): {new_count:,}개"
    )

    print(
        f"기존 편입 (4일 이상): {existing_count:,}개"
    )

    # ---------------------------------
    # 6. 편입 상태 검증
    # ---------------------------------

    validate_entry_status(
        current
    )

    # ---------------------------------
    # 7. 주가 차트 데이터 연결
    # ---------------------------------

    current, linked = attach_price_history(
        current
    )

    print(
        f"\n주가 차트 연결: {linked}/{len(current)}"
    )

    # ---------------------------------
    # 8. JSON 데이터 정리
    # ---------------------------------

    current = clean_values(
        current
    )

    # ---------------------------------
    # 9. ranking.json 저장
    # ---------------------------------

    save_json(
        OUTPUT_FILE,
        current
    )

    # ---------------------------------
    # 10. 최종 저장 검증
    # ---------------------------------

    saved = load_json(
        OUTPUT_FILE,
        []
    )

    if len(saved) != len(current):

        raise RuntimeError(
            "저장 데이터 개수가 일치하지 않습니다."
        )

    validate_entry_status(
        saved
    )

    # ---------------------------------
    # 11. 최종 결과
    # ---------------------------------

    print("\n================================")
    print("           분석 완료")
    print("================================")

    print(
        f"전체 분석 결과: {len(saved):,}개"
    )

    print(
        f"신규 편입: {new_count:,}개"
    )

    print(
        f"기존 편입: {existing_count:,}개"
    )

    print(
        f"주가 차트 연결: {linked:,}개"
    )

    print(
        f"저장 파일: {OUTPUT_FILE}"
    )

    print("\n시장 분석 작업 종료")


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
