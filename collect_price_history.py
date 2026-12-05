
import json
import os
import sys
import time
from datetime import datetime, timezone

from naver_client import get_monthly_price_data


RANKING_FILE = "data/ranking.json"
PRICE_FILE = "data/prices.json"
PREVIOUS_FILE = "data/prices.json"


def load_json(path):
    if not os.path.exists(path):
        return {}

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

    ranking = load_json(RANKING_FILE)

    if not isinstance(ranking, list) or not ranking:
        raise RuntimeError("랭킹 데이터가 없습니다.")

    previous_data = load_json(PREVIOUS_FILE)

    previous_stocks = previous_data.get("stocks", {})

    unique_stocks = {}

    for row in ranking:
        key = stock_key(row)
        unique_stocks[key] = row

    print(f"랭킹 행: {len(ranking)}")
    print(f"고유 종목: {len(unique_stocks)}")

    prices = {}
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

            if len(history) < 2:
                raise RuntimeError("주가 데이터 부족")

            latest = history[-1]
            previous = history[-2]

            close = latest["close"]
            change = close - previous["close"]

            change_rate = (
                change / previous["close"] * 100
                if previous["close"]
                else 0
            )

            prices[code] = {
                "name": name,
                "market": key[0],
                "close": close,
                "change": change,
                "change_rate": round(change_rate, 2),
                "prices": history
            }

            success += 1

            print(
                f"[완료] {index}/{len(unique_stocks)} "
                f"{name} {len(history)}일"
            )

        except Exception as e:
            failures += 1

            # 이전 차트 데이터 보존
            old = previous_stocks.get(code)

            if isinstance(old, dict) and old.get("prices"):
                prices[code] = old

            print(f"[실패] {name} {code}: {e}")

        time.sleep(0.25)

    output = {
        "updated_at": datetime.now(
            timezone.utc
        ).astimezone().strftime("%Y-%m-%d %H:%M:%S"),
        "total": len(prices),
        "success": success,
        "failures": failures,
        "stocks": prices
    }

    save_json(PRICE_FILE, output)

    print("\n===== 수집 결과 =====")
    print(f"성공: {success}")
    print(f"실패: {failures}")
    print(f"저장 종목: {len(prices)}")
    print(f"저장 파일: {PRICE_FILE}")

    if success == 0:
        raise RuntimeError(
            "신규 주가 데이터를 하나도 수집하지 못했습니다."
        )


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[차트 수집 오류] {e}", flush=True)
        sys.exit(1)
