
import json
import os
import sys
import time
from datetime import date

from naver_client import get_monthly_price_data


RANKING_FILE = "data/ranking.json"
PRICE_FILE = "data/prices.json"
PREVIOUS_PRICE_FILE = "data/prices.json"


def load_json(path, default):
    if not os.path.exists(path):
        return default

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)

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

    ranking = load_json(RANKING_FILE, [])

    if not isinstance(ranking, list) or not ranking:
        raise RuntimeError("랭킹 데이터가 없습니다.")

    old_data = load_json(PREVIOUS_PRICE_FILE, {})

    old_stocks = old_data.get("stocks", {})

    if not isinstance(old_stocks, dict):
        old_stocks = {}

    unique_stocks = {}

    for row in ranking:
        key = stock_key(row)
        unique_stocks[key] = row

    print(f"랭킹 행: {len(ranking)}")
    print(f"고유 종목: {len(unique_stocks)}")

    result = {}

    success = 0
    failures = 0

    for index, (key, stock) in enumerate(
        unique_stocks.items(), 1
    ):

        market, code = key
        name = stock.get("name", code)

        try:

            history = get_monthly_price_data(
                code,
                timeout=15,
                retries=3
            )

            if not isinstance(history, list) or len(history) < 2:
                raise ValueError("주가 데이터 부족")

            history = sorted(
                history,
                key=lambda x: x["date"]
            )

            result[code] = {
                "market": market,
                "name": name,
                "close": history[-1]["close"],
                "prices": history
            }

            success += 1

            print(
                f"[완료] {index}/{len(unique_stocks)} "
                f"{name} {len(history)}일"
            )

        except Exception as e:

            failures += 1

            # 기존 데이터 보존
            if code in old_stocks:
                result[code] = old_stocks[code]

                print(
                    f"[보존] {name} {code}: "
                    "이전 차트 데이터 사용"
                )
            else:
                print(
                    f"[실패] {name} {code}: {e}"
                )

        time.sleep(0.25)

    # prices.json 저장
    output = {
        "updated_at": date.today().isoformat(),
        "stocks": result
    }

    save_json(PRICE_FILE, output)

    # ranking.json에도 price_history 저장
    for row in ranking:

        code = str(row.get("code", "")).zfill(6)

        stock_data = result.get(code, {})

        prices = stock_data.get("prices", [])

        row["price_history"] = prices

    save_json(RANKING_FILE, ranking)

    print("\n===== 수집 결과 =====")
    print(f"성공: {success}")
    print(f"실패: {failures}")
    print(f"저장 종목: {len(result)}")
    print(f"주가 파일: {PRICE_FILE}")
    print(f"랭킹 파일: {RANKING_FILE}")

    if not result:
        raise RuntimeError(
            "주가 데이터를 하나도 확보하지 못했습니다."
        )


if __name__ == "__main__":

    try:
        main()

    except Exception as e:
        print(f"[오류] {e}", flush=True)
        sys.exit(1)
