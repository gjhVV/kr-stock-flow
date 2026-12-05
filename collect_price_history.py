
import json
import os
import sys
import time

from naver_client import get_monthly_price_data

RANKING_FILE = "data/ranking.json"
PREVIOUS_FILE = "data/previous_ranking.json"


def load_json(path):
    if not os.path.exists(path):
        return []

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError(f"JSON 형식 오류: {path}")

    return data


def save_json(path, data):
    temp = path + ".tmp"

    with open(temp, "w", encoding="utf-8") as f:
        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temp, path)


def stock_key(row):
    return (
        str(row.get("market", "")),
        str(row.get("code", "")).zfill(6)
    )


def main():

    print("===== 1개월 주가 수집 시작 =====")

    ranking = load_json(RANKING_FILE)
    previous = load_json(PREVIOUS_FILE)

    if not ranking:
        raise RuntimeError("랭킹 데이터가 없습니다.")

    previous_history = {}

    for row in previous:
        history = row.get("price_history")

        if isinstance(history, list) and history:
            previous_history[stock_key(row)] = history

    unique_stocks = {}

    for row in ranking:
        unique_stocks[stock_key(row)] = row

    print(f"랭킹 행: {len(ranking)}")
    print(f"고유 종목: {len(unique_stocks)}")

    history_cache = {}

    success = 0
    failures = 0

    for index, (key, stock) in enumerate(
        unique_stocks.items(), 1
    ):

        code = key[1]
        name = stock.get("name", code)

        try:

            history = get_monthly_price_data(
                code,
                timeout=10,
                retries=2
            )

            history_cache[key] = history
            success += 1

            print(
                f"[완료] {index}/{len(unique_stocks)} "
                f"{name} {len(history)}일",
                flush=True
            )

        except Exception as e:

            failures += 1

            history_cache[key] = previous_history.get(
                key, []
            )

            print(
                f"[실패] {name} {code}: {e}",
                flush=True
            )

        time.sleep(0.25)

    for row in ranking:

        key = stock_key(row)

        row["price_history"] = history_cache.get(
            key, []
        )

    save_json(RANKING_FILE, ranking)

    print("\n===== 수집 결과 =====")
    print(f"성공: {success}")
    print(f"실패: {failures}")
    print(f"랭킹 행: {len(ranking)}")

    if success == 0:
        raise RuntimeError(
            "차트 데이터를 하나도 수집하지 못했습니다."
        )


if __name__ == "__main__":

    try:
        main()

    except Exception as e:
        print(f"[차트 수집 오류] {e}", flush=True)
        sys.exit(1)
