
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

NEW_OUTPUT = "data/new_entries.json"

EXISTING_OUTPUT = "data/existing_entries.json"


# ==========================================
# JSON 값 정리
# NaN / Infinity 방지
# ==========================================

def clean_json_values(data):

    if isinstance(data, dict):

        return {
            str(key): clean_json_values(value)
            for key, value in data.items()
        }

    if isinstance(data, (list, tuple)):

        return [
            clean_json_values(value)
            for value in data
        ]

    if data is None:
        return None

    if isinstance(data, np.bool_):
        return bool(data)

    if isinstance(data, np.integer):
        return int(data)

    if isinstance(data, (float, np.floating)):

        value = float(data)

        if not math.isfinite(value):
            return None

        return value

    if isinstance(data, np.ndarray):

        return clean_json_values(data.tolist())

    if isinstance(data, pd.Timestamp):

        if pd.isna(data):
            return None

        return data.isoformat()

    if isinstance(data, (pd.Series,)):
        return clean_json_values(data.tolist())

    if isinstance(data, float):

        if not math.isfinite(data):
            return None

    return data


# ==========================================
# JSON 안전 저장
# ==========================================

def save_json(path, data):

    directory = os.path.dirname(path)

    if directory:
        os.makedirs(directory, exist_ok=True)

    temp = path + ".tmp"

    cleaned_data = clean_json_values(data)

    try:

        with open(temp, "w", encoding="utf-8") as f:

            json.dump(
                cleaned_data,
                f,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
                default=str
            )

            f.flush()

            os.fsync(f.fileno())

        os.replace(temp, path)

        print(f"[저장 완료] {path}")

    finally:

        if os.path.exists(temp):
            os.remove(temp)


# ==========================================
# JSON 불러오기
# ==========================================

def load_json(path):

    if not os.path.exists(path):
        return []

    def reject_constant(value):

        raise ValueError(
            f"잘못된 JSON 상수: {value}"
        )

    with open(path, "r", encoding="utf-8") as f:

        data = json.load(
            f,
            parse_constant=reject_constant
        )

    if not isinstance(data, list):

        raise ValueError(
            f"JSON 형식 오류: {path}"
        )

    return data


# ==========================================
# 종목 식별 키
# ==========================================

def stock_key(row):

    return (
        str(row.get("market", "")),
        str(row.get("code", "")).zfill(6)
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
        filename
        for filename in os.listdir(RAW_DIR)
        if filename.endswith(".json")
        and "_failures" not in filename
        and not filename.endswith(".tmp")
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

        data = load_json(path)

        if not data:

            print(
                f"[경고] {filename}: 데이터 없음"
            )

            continue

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

    previous = load_json(PREVIOUS)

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

    for column in required:

        if column not in df.columns:

            raise RuntimeError(
                f"이전 랭킹 필드 누락: {column}"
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

def mark_new_entries(
    current_df,
    previous_df
):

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
            str(row["code"]).zfill(6)
        )

        previous_map[key] = int(
            row["rank"]
        )

    previous_ranks = []

    new_flags = []

    for _, row in result.iterrows():

        key = (
            str(row["market"]),
            str(row["investor"]),
            str(row["code"]).zfill(6)
        )

        old_rank = previous_map.get(key)

        previous_ranks.append(old_rank)

        new_flags.append(
            old_rank is None
        )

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
            "analyze() 반환 형식 오류: "
            f"{type(data).__name__}"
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
        col
        for col in required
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

    result["rank"] = (
        result["rank"]
        .astype(int)
    )

    return result


# ==========================================
# 이전 차트 데이터 보존
# ==========================================

def preserve_price_history(
    ranking_data,
    previous
):

    history_map = {}

    for row in previous:

        history = row.get(
            "price_history"
        )

        if isinstance(history, list) and history:

            history_map[
                stock_key(row)
            ] = history

    preserved = 0

    for row in ranking_data:

        key = stock_key(row)

        if key in history_map:

            row["price_history"] = (
                history_map[key]
            )

            preserved += 1

        else:

            row["price_history"] = []

    print(
        f"[차트 보존] 이전 차트 데이터 "
        f"{preserved}개 종목 연결"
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

        print(
            f"신규 편입: {new_count}"
        )

        print(
            f"기존 편입: {existing_count}"
        )

    for market in [
        "KOSPI",
        "KOSDAQ"
    ]:

        market_df = result[
            result["market"] == market
        ]

        print(
            f"\n{market}: {len(market_df)}개"
        )

        for investor in sorted(
            market_df["investor"].unique()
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

    print(
        " 국내 투자자 순매수 분석 시작"
    )

    print("================================")

    # 1. 원본 데이터 통합

    records = merge_raw_files()

    # 2. 이전 데이터 불러오기

    previous = load_json(
        PREVIOUS
    )

    previous_df = load_previous_ranking()

    # 3. 통합 데이터 저장

    save_json(
        SOURCE,
        records
    )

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
            "분석 결과가 비어 있습니다. "
            "기존 랭킹 유지."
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

    # 8. 기존 차트 데이터 보존

    ranking_data = preserve_price_history(
        ranking_data,
        previous
    )

    # 9. JSON 저장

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

    # 10. 통합 데이터 저장 완료

    print_summary(result)

    print("\n===== 파일 저장 완료 =====")

    print(
        f"전체 랭킹: {OUTPUT}"
    )

    print(
        f"신규 편입: {NEW_OUTPUT}"
    )

    print(
        f"기존 편입: {EXISTING_OUTPUT}"
    )

    print(
        f"통합 데이터: {SOURCE}"
    )

    # 11. JSON 최종 검증

    print("\n===== JSON 최종 검증 =====")

    for path in [
        SOURCE,
        OUTPUT,
        NEW_OUTPUT,
        EXISTING_OUTPUT
    ]:

        with open(
            path,
            "r",
            encoding="utf-8"
        ) as f:

            json.load(
                f,
                parse_constant=lambda value: (
                    (_ for _ in ()).throw(
                        ValueError(
                            f"잘못된 JSON 값: {value}"
                        )
                    )
                )
            )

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
