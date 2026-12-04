
import json
import os

from analyzer import analyze

SOURCE = "data/merged.json"
OUTPUT = "data/ranking.json"
PREVIOUS = "data/previous_ranking.json"


def main():

    if not os.path.exists(SOURCE):
        raise FileNotFoundError(SOURCE)

    # 이전 랭킹 보관
    if os.path.exists(OUTPUT):
        with open(OUTPUT, encoding="utf-8") as f:
            old_data = json.load(f)

        temp = PREVIOUS + ".tmp"

        with open(temp, "w", encoding="utf-8") as f:
            json.dump(
                old_data,
                f,
                ensure_ascii=False
            )

        os.replace(temp, PREVIOUS)

    # 새로운 분석
    with open(SOURCE, encoding="utf-8") as f:
        records = json.load(f)

    result = analyze(records)

    os.makedirs("data", exist_ok=True)

    temp = OUTPUT + ".tmp"

    with open(temp, "w", encoding="utf-8") as f:
        json.dump(
            result.to_dict(orient="records"),
            f,
            ensure_ascii=False,
            default=str
        )

    os.replace(temp, OUTPUT)

    print("신규 랭킹 생성 완료")
    print("전체 종목:", len(result))


if __name__ == "__main__":
    main()
