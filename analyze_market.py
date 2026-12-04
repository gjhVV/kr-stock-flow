
import json
import os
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
            indent=2
        )

    os.replace(
        temp,
        path
    )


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

        print(
            f"[경고] 파일 읽기 실패: {path} - {e}"
        )

        return []


# ==========================================
# 수집 파일 통합
# ==========================================

def merge_raw_files():

    records = []

    if not os.path.exists(RAW_DIR):

        raise FileNotFoundError(
            "data/raw 폴더가 없습니다."
        )

    files = sorted(
        filename
        for filename in os.listdir(RAW_DIR)
        if filename.endswith(".json")
        and "_failures" not in filename
    )

    if not files:

        raise RuntimeError(
            "수집된 JSON 파일이 없습니다."
        )

    print(
        f"수집 파일 개수: {len(files)}"
    )

    for filename in files:

        path = os.path.join(
            RAW_DIR,
            filename
        )

        data = load_json(path)

        print(
            f"[통합] {filename}: {len(data)}행"
        )

        records.extend(data)

    if not records:

        raise RuntimeError(
            "통합할 데이터가 없습니다."
        )

    print(
        f"전체 수집 행: {len(records)}"
    )

    return records


# ==========================================
# 이전 순위 준비
# ==========================================

def load_previous_ranking():

    previous = load_json(OUTPUT)

    if not previous:
        previous = load_json(PREVIOUS)

    if not previous:

        print(
            "[안내] 이전 랭킹이 없어 신규 편입 비교를 건너뜁니다."
        )

        return pd.DataFrame()

    previous_df = pd.DataFrame(previous)

    required = {
        "market",
        "investor",
        "code",
        "rank"
    }

    if not required.issubset(
        previous_df.columns
    ):

        print(
            "[경고] 이전 랭킹 형식이 올바르지 않습니다."
        )

        return pd.DataFrame()

    previous_df["rank"] = pd.to_numeric(
        previous_df["rank"],
        errors="coerce"
    )

    previous_df = previous_df.dropna(
        subset=["rank"]
    )

    return previous_df


# ==========================================
# 신규 편입 비교
# ==========================================

def mark_new_entries(current_df, previous_df):

    current_df = current_df.copy()

    if current_df.empty:
        return current_df

    if previous_df.empty:

        current_df["previous_rank"] = None
        current_df["is_new_entry"] = None

        return current_df

    current_df["code"] = (
        current_df["code"]
        .astype(str)
        .str.zfill(6)
    )

    previous_df = previous_df.copy()

    previous_df["code"] = (
        previous_df["code"]
        .astype(str)
        .str.zfill(6)
    )

    previous_map = {}

    for _, row in previous_df.iterrows():

        key = (
            row["market"],
            row["investor"],
            row["code"]
        )

        previous_map[key] = int(
            row["rank"]
        )

    previous_ranks = []
    new_flags = []

    for _, row in current_df.iterrows():

        key = (
            row["market"],
            row["investor"],
            row["code"]
        )

        old_rank = previous_map.get(key)

        if old_rank is None:

            previous_ranks.append(None)
            new_flags.append(True)

        else:

            previous_ranks.append(old_rank)

            new_flags.append(
                old_rank > 20
            )

    current_df["previous_rank"] = (
        previous_ranks
    )

    current_df["is_new_entry"] = (
        new_flags
    )

    return current_df


# ==========================================
# 분석 결과 출력
# ==========================================

def print_summary(result):

    if result.empty:

        print(
            "3일 연속 순매수 종목이 없습니다."
        )

        return

    print("\n========== 분석 결과 ==========")

    print(
        f"전체 분석 종목: {len(result)}"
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
            f"{market}: {len(market_df)}개"
        )


# ==========================================
# 메인 실행
# ==========================================

def main():

    print("\n===== 투자자 순매수 분석 시작 =====\n")

    # 1. 수집 데이터 통합

    records = merge_raw_files()

    save_json(
        SOURCE,
        records
    )

    # 2. 기존 랭킹 불러오기

    previous_df = load_previous_ranking()

    # 3. 최신 데이터 분석

    current_df = analyze(
        records
    )

    if current_df.empty:

        raise RuntimeError(
            "분석 결과가 비어 있습니다. "
            "기존 랭킹을 덮어쓰지 않습니다."
        )

    # 4. 이전 랭킹과 비교

    current_df = mark_new_entries(
        current_df,
        previous_df
    )

    # 5. 신규 편입 종목 추출

    if not previous_df.empty:

        new_entries = current_df[
            current_df["is_new_entry"] == True
        ].copy()

    else:

        new_entries = pd.DataFrame()

    # 6. 이전 랭킹 백업

    old_ranking = load_json(OUTPUT)

    if old_ranking:

        save_json(
            PREVIOUS,
            old_ranking
        )

    # 7. 최신 랭킹 저장

    ranking_records = current_df.to_dict(
        orient="records"
    )

    save_json(
        OUTPUT,
        ranking_records
    )

    # 8. 신규 편입 데이터 저장

    save_json(
        NEW_OUTPUT,
        new_entries.to_dict(
            orient="records"
        )
    )

    # 9. 결과 출력

    print_summary(current_df)

    print("\n===== 저장 완료 =====")

    print(f"전체 랭킹: {OUTPUT}")

    print(f"이전 랭킹: {PREVIOUS}")

    print(f"신규 편입: {NEW_OUTPUT}")

    print("\n분석 완료!")


if __name__ == "__main__":

    main()
