
import json
import os

RAW_DIR = "data/raw"
OUTPUT_DIR = "data"

MARKETS = ("kospi", "kosdaq")
TOTAL_SHARDS = 9


def main():

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    all_records = []

    # =====================================
    # 1. KOSPI / KOSDAQ 데이터 수집
    # =====================================

    for market in MARKETS:

        for shard in range(TOTAL_SHARDS):

            path = os.path.join(
                RAW_DIR,
                f"{market}_{shard}.json"
            )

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

            all_records.extend(records)

            print(
                f"[완료] {path}: {len(records)}행",
                flush=True
            )

    # =====================================
    # 2. 중복 데이터 제거
    # =====================================

    unique = {}

    for row in all_records:

        if not isinstance(row, dict):
            continue

        key = (
            row.get("market"),
            row.get("code"),
            row.get("investor"),
            row.get("date")
        )

        unique[key] = row

    merged = list(unique.values())

    # =====================================
    # 3. 데이터 정렬
    # =====================================

    merged.sort(
        key=lambda x: (
            str(x.get("market", "")),
            str(x.get("code", "")),
            str(x.get("investor", "")),
            str(x.get("date", ""))
        )
    )

    # =====================================
    # 4. JSON 저장
    # =====================================

    output = os.path.join(
        OUTPUT_DIR,
        "merged.json"
    )

    temp = output + ".tmp"

    with open(
        temp,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            merged,
            f,
            ensure_ascii=False,
            allow_nan=False,
            indent=2
        )

    os.replace(temp, output)

    # =====================================
    # 5. 결과 출력
    # =====================================

    print("\n========== 병합 결과 ==========")

    print(
        f"전체 수집 행: {len(all_records):,}"
    )

    print(
        f"중복 제거 후: {len(merged):,}"
    )

    print(
        f"중복 제거 행: {len(all_records) - len(merged):,}"
    )

    print(
        f"저장 파일: {output}"
    )

    print("병합 작업 완료!")


if __name__ == "__main__":
    main()
