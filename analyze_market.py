
import json
import os
import sys
import math
import pandas as pd
import numpy as np

from analyzer import analyze


# ==========================================
# 파일 경로
# ==========================================

RAW_DIR = "data/raw"

SOURCE = "data/merged.json"
OUTPUT = "data/ranking.json"
PREVIOUS = "data/previous_ranking.json"
PRICE_FILE = "data/prices.json"

NEW_OUTPUT = "data/new_entries.json"
EXISTING_OUTPUT = "data/existing_entries.json"


# ==========================================
# 모든 JSON 데이터 정리
# NaN / Infinity / pandas 결측값 제거
# ==========================================

def clean_json_values(data):

    if data is None:
        return None

    if data is pd.NA or data is pd.NaT:
        return None

    if isinstance(data, dict):

        return {
            str(k): clean_json_values(v)
            for k, v in data.items()
        }

    if isinstance(data, (list, tuple)):

        return [
            clean_json_values(v)
            for v in data
        ]

    if isinstance(data, np.ndarray):
        return clean_json_values(data.tolist())

    if isinstance(data, pd.Series):
        return clean_json_values(data.tolist())

    if isinstance(data, pd.Timestamp):

        if pd.isna(data):
            return None

        return data.isoformat()

    if isinstance(data, np.bool_):
        return bool(data)

    if isinstance(data, (np.integer,)):
        return int(data)

    if isinstance(data, (float, np.floating)):

        value = float(data)

        if not math.isfinite(value):
            return None

        return value

    if isinstance(data, float):

        if not math.isfinite(data):
            return None

    return data


# ==========================================
# JSON 안전 저장
# 임시 파일 저장 후 검증 및 교체
# ==========================================

def save_json(path, data):

    directory = os.path.dirname(path)

    if directory:
        os.makedirs(directory, exist_ok=True)

    temp = path + ".tmp"

    cleaned = clean_json_values(data)

    try:

        with open(temp, "w", encoding="utf-8") as f:

            json.dump(
                cleaned,
                f,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
                default=str
            )

            f.flush()
            os.fsync(f.fileno())

        # 저장된 JSON 재검증
        with open(temp, "r", encoding="utf-8") as f:

            json.load(
                f,
                parse_constant=lambda value: (
                    (_ for _ in ()).throw(
                        ValueError(
                            f"잘못된 JSON 상수: {value}"
                        )
                    )
                )
            )

        os.replace(temp, path)

        print(f"[저장 완료] {path}")

    finally:

        if os.path.exists(temp):
            os.remove(temp)


# ==========================================
# JSON 불러오기
# ==========================================

def load_json(path, default=None):

    if not os.path.exists(path):
        return default

    def reject_constant(value):

        raise ValueError(
            f"잘못된 JSON 상수: {value}"
        )

    with open(path, "r", encoding="utf-8") as f:

        return json.load(
            f,
            parse_constant=reject_constant
        )


# ==========================================
# 종목 코드 정규화
# ==========================================

def normalize_code(code):

    return str(code or "").strip().zfill(6)


def stock_key(row):

    return (
        str(row.get("market", "")).strip().upper(),
        normalize_code(row.get("code", ""))
    )


def storage_key(market, code):

    return (
        f"{str(market).strip().upper()}_"
        f"{normalize_code(code)}"
    )


# ==========================================
# 원본 데이터 통합
# ==========================================

def merge_raw_files():

    if not os.path.isdir(RAW_DIR):

        raise FileNotFoundError(
            "data/raw 폴더가 없습니다."
        )

    files = sorted(
        f for f in os.listdir(RAW_DIR)
        if f.endswith(".json")
        and "_failures" not in f
        and not f.endswith(".tmp")
    )

    if not files:

        raise RuntimeError(
            "수집된 JSON 파일이 없습니다."
        )

    records = []

    print("\n===== 수집 데이터 통합 =====")

    for filename in files:

        path = os.path.join(
            RAW_DIR,
            filename
        )

        data = load_json(path, [])

        if not isinstance(data, list):

            raise ValueError(
                f"JSON 형식 오류: {filename}"
            )

        print(
            f"[통합] {filename}: {len(data)}행"
        )

        records.extend(data)

    if not records:

        raise RuntimeError(
            "통합할 데이터가 없습니다."
        )

    print(
        f"\n전체 수집 행: {len(records)}"
    )

    return records


# ==========================================
# 이전 랭킹 불러오기
# ==========================================

def load_previous_ranking():

    previous = load_json(
        PREVIOUS,
        []
    )

    if not isinstance(previous, list):

        raise ValueError(
            "previous_ranking.json 형식 오류"
        )

    if not previous:

        print(
            "[안내] 이전 랭킹이 없습니다."
        )

        return pd.DataFrame()

    df = pd.DataFrame(previous)

    required = [
        "market",
        "investor",
        "code",
        "rank"
    ]

    for col in required:

        if col not in df.columns:

            raise RuntimeError(
                f"이전 랭킹 필드 누락: {col}"
            )

    df["code"] = (
        df["code"]
        .astype(str)
        .str.zfill(6)
    )

    df["rank"] = pd.to_numeric(
        df["rank"],
        errors="coerce"
    )

    return df.dropna(
        subset=["rank"]
    )


# ==========================================
# 신규 편입 판정
# ==========================================

def mark_new_entries(current_df, previous_df):

    result = current_df.copy()

    if result.empty:
        return result

    result["code"] = (
        result["code"]
        .astype(str)
        .str.zfill(6)
    )

    if previous_df.empty:

        result["previous_rank"] = None
        result["is_new_entry"] = None

        return result

    previous_top20 = previous_df[
        previous_df["rank"] <= 20
    ]

    previous_map = {}

    for _, row in previous_top20.iterrows():

        key = (
            str(row["market"]),
            str(row["investor"]),
            normalize_code(row["code"])
        )

        previous_map[key] = int(row["rank"])

    previous_ranks = []
    new_flags = []

    for _, row in result.iterrows():

        key = (
            str(row["market"]),
            str(row["investor"]),
            normalize_code(row["code"])
        )

        old_rank = previous_map.get(key)

        previous_ranks.append(old_rank)

        new_flags.append(old_rank is None)

    result["previous_rank"] = previous_ranks
    result["is_new_entry"] = new_flags

    return result


# ==========================================
# 분석 결과 정규화
# ==========================================

def normalize_analysis_result(data):

    if isinstance(data, pd.DataFrame):

        result = data.copy()

    elif isinstance(data, list):

        result = pd.DataFrame(data)

    elif isinstance(data, dict):

        result = pd.DataFrame(data)

    else:

        raise TypeError(
            "analyze() 반환 형식 오류"
        )

    if result.empty:
        return result

    required = [
        "market",
        "investor",
        "code",
        "name",
        "rank",
        "net_quantity",
        "net_amount",
        "dates"
    ]

    missing = [
        col for col in required
        if col not in result.columns
    ]

    if missing:

        raise RuntimeError(
            f"분석 결과 필드 누락: {missing}"
        )

    result["code"] = (
        result["code"]
        .astype(str)
        .str.zfill(6)
    )

    result["rank"] = pd.to_numeric(
        result["rank"],
        errors="coerce"
    )

    result = result.dropna(
        subset=["rank"]
    )

    result["rank"] = result["rank"].astype(int)

    return result


# ==========================================
# prices.json 불러오기
# ==========================================

def load_price_history():

    data = load_json(
        PRICE_FILE,
        {}
    )

    if not isinstance(data, dict):

        raise ValueError(
            "prices.json 형식 오류"
        )

    stocks = data.get("stocks", {})

    if not isinstance(stocks, dict):

        raise ValueError(
            "prices.json stocks 형식 오류"
        )

    print(
        f"[주가 데이터] {len(stocks)}개 종목 불러오기"
    )

    return stocks


# ==========================================
# 주가 차트 연결 및 이전 데이터 보존
# ==========================================

def connect_price_history(
    ranking_data,
    price_stocks,
    previous
):

    previous_map = {}

    for row in previous:

        if not isinstance(row, dict):
            continue

        history = row.get("price_history")

        if isinstance(history, list) and len(history) >= 2:

            previous_map[
                stock_key(row)
            ] = history

    linked = 0
    preserved = 0

    for row in ranking_data:

        key = storage_key(
            row.get("market", ""),
            row.get("code", "")
        )

        stock_data = price_stocks.get(
            key,
            {}
        )

        history = stock_data.get(
            "prices",
            []
        )

        if isinstance(history, list) and len(history) >= 2:

            row["price_history"] = history
            linked += 1

        else:

            old_history = previous_map.get(
                stock_key(row),
                []
            )

            row["price_history"] = old_history

            if old_history:
                preserved += 1

    print(
        f"[차트 연결] prices.json: {linked}개"
    )

    print(
        f"[차트 보존] 이전 랭킹: {preserved}개"
    )

    return ranking_data


# ==========================================
# 분석 결과 출력
# ==========================================

def print_summary(result):

    print("\n===== 분석 결과 =====")

    if result.empty:

        print("분석 결과가 없습니다.")
        return

    print(
        f"전체 분석 행: {len(result)}"
    )

    if "is_new_entry" in result.columns:

        new_count = (
            result["is_new_entry"] == True
        ).sum()

        existing_count = (
            result["is_new_entry"] == False
        ).sum()

        print(f"신규 편입: {new_count}")
        print(f"기존 편입: {existing_count}")

    for market in ["KOSPI", "KOSDAQ"]:

        market_df = result[
            result["market"] == market
        ]

        print(
            f"\n{market}: {len(market_df)}개"
        )

        for investor in sorted(
            market_df["investor"].dropna().unique()
        ):

            count = len(
                market_df[
                    market_df["investor"] == investor
                ]
            )

            print(
                f"  {investor}: {count}개"
            )


# ==========================================
# 메인
# ==========================================

def main():

    print("\n================================")
    print(" 국내 투자자 순매수 분석 시작")
    print("================================")

    os.makedirs("data", exist_ok=True)

    # 1. 원본 데이터 통합

    records = merge_raw_files()

    # 2. 이전 랭킹 불러오기

    previous = load_json(
        PREVIOUS,
        []
    )

    if not isinstance(previous, list):
        raise ValueError("이전 랭킹 형식 오류")

    previous_df = load_previous_ranking()

    # 3. 주가 데이터 불러오기

    price_stocks = load_price_history()

    # 4. 투자자 분석

    print(
        "\n===== 투자자 분석 시작 ====="
    )

    raw_result = analyze(records)

    current_df = normalize_analysis_result(
        raw_result
    )

    if current_df.empty:

        raise RuntimeError(
            "분석 결과가 비어 있습니다. 기존 파일을 유지합니다."
        )

    # 5. 신규 편입 판정

    result = mark_new_entries(
        current_df,
        previous_df
    )

    # 6. 신규 및 기존 종목

    if previous_df.empty:

        new_entries = pd.DataFrame()
        existing_entries = pd.DataFrame()

    else:

        new_entries = result[
            result["is_new_entry"] == True
        ].copy()

        existing_entries = result[
            result["is_new_entry"] == False
        ].copy()

    # 7. JSON 변환

    ranking_data = result.to_dict(
        orient="records"
    )

    new_data = new_entries.to_dict(
        orient="records"
    )

    existing_data = existing_entries.to_dict(
        orient="records"
    )

    # 8. 주가 차트 연결

    ranking_data = connect_price_history(
        ranking_data,
        price_stocks,
        previous
    )

    # 9. 모든 데이터 NaN 정리

    ranking_data = clean_json_values(ranking_data)
    new_data = clean_json_values(new_data)
    existing_data = clean_json_values(existing_data)
    records = clean_json_values(records)

    # 10. 통합 데이터 저장

    save_json(
        SOURCE,
        records
    )

    # 11. 랭킹 저장

    save_json(
        OUTPUT,
        ranking_data
    )

    save_json(
        NEW_OUTPUT,
        new_data
    )

    save_json(
        EXISTING_OUTPUT,
        existing_data
    )

    # 12. 결과 출력

    print_summary(result)

    print("\n===== 파일 저장 완료 =====")

    print(f"전체 랭킹: {OUTPUT}")
    print(f"신규 편입: {NEW_OUTPUT}")
    print(f"기존 편입: {EXISTING_OUTPUT}")
    print(f"통합 데이터: {SOURCE}")
    print(f"주가 데이터: {PRICE_FILE}")

    # 13. 최종 JSON 검증

    print("\n===== JSON 최종 검증 =====")

    for path in [
        SOURCE,
        OUTPUT,
        NEW_OUTPUT,
        EXISTING_OUTPUT
    ]:

        load_json(path)

        print(
            f"[검증 성공] {path}"
        )

    print("\n분석 작업 완료!")


# ==========================================
# 실행
# ==========================================

if __name__ == "__main__":

    try:

        main()

    except Exception as e:

        print(
            f"\n[분석 오류] {e}",
            flush=True
        )

        sys.exit(1)
