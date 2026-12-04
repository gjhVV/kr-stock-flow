
import json
import os

from analyzer import analyze


def main():
    source = "data/merged.json"
    output = "data/ranking.json"

    if not os.path.exists(source):
        raise FileNotFoundError(source)

    with open(source, encoding="utf-8") as f:
        records = json.load(f)

    result = analyze(records)

    os.makedirs("data", exist_ok=True)

    temp = output + ".tmp"

    with open(temp, "w", encoding="utf-8") as f:
        json.dump(
            result.to_dict(orient="records"),
            f,
            ensure_ascii=False,
            default=str
        )

    os.replace(temp, output)

    print(f"랭킹 생성 완료: {len(result)}개")


if __name__ == "__main__":
    main()

