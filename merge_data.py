
import json
import os

RAW_DIR = "data/raw"
OUTPUT_DIR = "data"


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    all_records = []

    for market in ("kospi", "kosdaq"):
        for shard in range(3):
            path = f"{RAW_DIR}/{market}_{shard}.json"

            if not os.path.exists(path):
                raise FileNotFoundError(path)

            with open(path, encoding="utf-8") as f:
                records = json.load(f)

            if not isinstance(records, list):
                raise ValueError(f"잘못된 파일: {path}")

            all_records.extend(records)

            print(f"{path}: {len(records)}행")

    unique = {}

    for row in all_records:
        key = (
            row.get("market"),
            row.get("code"),
            row.get("investor"),
            row.get("date")
        )

        unique[key] = row

    output = f"{OUTPUT_DIR}/merged.json"
    temp = output + ".tmp"

    with open(temp, "w", encoding="utf-8") as f:
        json.dump(
            list(unique.values()),
            f,
            ensure_ascii=False
        )

    os.replace(temp, output)

    print(f"통합 완료: {len(unique)}행")


if __name__ == "__main__":
    main()

