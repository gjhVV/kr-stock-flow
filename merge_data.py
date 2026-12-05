
import json
import os
import math

RAW_DIR = "data/raw"
OUTPUT_DIR = "data"
TOTAL_SHARDS = 9


def clean_json_values(data):

    if isinstance(data, dict):
        return {
            str(k): clean_json_values(v)
            for k, v in data.items()
        }

    if isinstance(data, list):
        return [
            clean_json_values(v)
            for v in data
        ]

    if isinstance(data, float):
        if not math.isfinite(data):
            return None

    return data


def main():

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    all_records = []

    for market in ("kospi", "kosdaq"):

        for shard in range(TOTAL_SHARDS):

            path = f"{RAW_DIR}/{market}_{shard}.json"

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
                f"{path}: {len(records)}행",
                flush=True
            )

    unique = {}

    for row in all_records:

        key = (
            row.get("market"),
            row.get("code"),
            row.get("investor"),
            row.get("date")
        )

        unique[key] = row

    cleaned = clean_json_values(
        list(unique.values())
    )

    output = f"{OUTPUT_DIR}/merged.json"
    temp = output + ".tmp"

    with open(
        temp,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            cleaned,
            f,
            ensure_ascii=False,
            indent=2,
            allow_nan=False
        )

    # 저장 결과 검증
    with open(
        temp,
        "r",
        encoding="utf-8"
    ) as f:

        check = json.load(f)

    if not isinstance(check, list):
        raise ValueError(
            "merged.json 검증 실패"
        )

    os.replace(temp, output)

    print("=" * 40)
    print(f"전체 원본 행: {len(all_records)}")
    print(f"중복 제거 후: {len(unique)}")
    print(f"통합 완료: {output}")
    print("=" * 40)


if __name__ == "__main__":
    main()
