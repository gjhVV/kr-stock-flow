
import json
import os
import sys
import pandas as pd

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
# JSON 저장
# ==========================================

def save_json(path, data):

    os.makedirs(
        os.path.dirname(path),
        exist_ok=True
    )

    temp = path + ".tmp"

    with open(
        temp,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2,
            default=str
        )

    os.replace(temp, path)


# ==========================================
# JSON 불러오기
# ==========================================

def load_json(path):

    if not os.path.exists(path):
        return []

    try:

        with open(
            path,
            "r",
            encoding="utf-8"
        ) as f:

            data = json.load(f)

        if isinstance(data, list):
            return data

        return []

    except (
        json.JSONDecodeError,
        OSError
    ) as e:

        raise RuntimeError(
            f"JSON 파일 읽기 실패: {path} - {e}"
        )


# ==========================================
# 수집 파일 통합
# ==========================================

def merge_raw_files():

    if not os.path.isdir(RAW_DIR):

        raise FileNotFoundError(
            "data/raw 폴더가 없습니다."
        )

    records = []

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

    if not all(
        column in df.columns
        for column in required
    ):

        raise RuntimeError(
            "이전 랭킹 파일의 컬럼이 올바르지 않습니다."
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

    df = df.dropna(
        subset=["rank"]
    )

    return df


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

    # 첫 실행

    if previous_df.empty:

        result["previous_rank"] = None
        result["is_new_entry"] = None

        print(
            "[안내] 첫 실행이므로 신규 편입 판정 불가"
        )

        return result

    # 이전 TOP 20만 비교 대상으로 사용

    previous_top20 = previous_df[
        previous_df["rank"] <= 20
    ].copy()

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

        if old_rank is None:

            previous_ranks.append(None)

            new_flags.append(True)

        else:

            previous_ranks.append(old_rank)

            new_flags.append(False)

    result["previous_rank"] = previous_ranks

    result["is_new_entry"] = new_flags

    return result


# ==========================================
# 투자자별 결과 출력
# ==========================================

def print_summary(result):

    print("\n===== 분석 결과 =====")

    if result.empty:

        print(
            "3일 연속 순매수 종목이 없습니다."
        )

        return

    print(
        f"전체 종목: {len(result)}"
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

        for investor in result[
            "investor"
        ].unique():

            count = len(
                market_df[
                    market_df["investor"] == investor
                ]
            )

            print(
                f"  {investor}: {count}개"
            )


# ==========================================
# 메인 실행
# ==========================================

def main():

    print(
        "\n================================"
    )

    print(
        " 국내 투자자 순매수 분석 시작"
    )

    print(
        "================================\n"
    )

    # 1. 수집 데이터 통합

    records = merge_raw_files()

    # 2. 이전 랭킹 불러오기
    # collect.yml에서 미리 백업한 파일 사용

    previous_df = load_previous_ranking()

    # 3. 통합 데이터 저장

    save_json(
        SOURCE,
        records
    )

    # 4. 3일 연속 순매수 분석

    current_df = analyze(records)

    if current_df.empty:

        raise RuntimeError(
            "분석 결과가 비어 있습니다. "
            "기존 랭킹을 유지합니다."
        )

    # 5. 신규 편입 판정

    result = mark_new_entries(
        current_df,
        previous_df
    )

    # 6. 신규 종목 추출

    if previous_df.empty:

        new_entries = []

        existing_entries = []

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

    # 8. 결과 저장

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

    # 9. 결과 출력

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

    print(
        "\n분석 작업 완료!"
    )


if __name__ == "__main__":

    try:

        main()

    except Exception as e:

        print(
            f"\n[분석 오류] {e}",
            flush=True
        )

        sys.exit(1)
