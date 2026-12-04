
import FinanceDataReader as fdr
import pandas as pd
import json
import os
import time

from concurrent.futures import ThreadPoolExecutor, as_completed
from naver_client import get_investor_data
from analyzer import normalize_rows, analyze

def collect_market(market):
    listing = fdr.StockListing(market)

    records = []

    for _, stock in listing.iterrows():
        code = str(stock["Code"]).zfill(6)
        name = stock["Name"]

        try:
            payload = get_investor_data(code)

            rows = normalize_rows(
                payload, code, name, market
            )
            records.extend(rows)

        except Exception as e:
            print(f"수집 실패: {code} {name}: {e}")

    return records


def main():
    all_records = []

    # 종목 수가 많으므로 시장별 순차 수집
    for market in ["KOSPI", "KOSDAQ"]:
        print(f"{market} 수집 시작")
        all_records.extend(collect_market(market))

    ranking = analyze(all_records)

    os.makedirs("data", exist_ok=True)

    if ranking.empty:
        print("유효한 3일 연속 순매수 결과가 없습니다.")
        raise RuntimeError("분석 결과 없음: 기존 데이터를 덮어쓰지 않습니다.")

    output = ranking.copy()
    output["dates"] = output["dates"].apply(list)

    with open(
        "data/ranking.json",
        "w",
        encoding="utf-8"
    ) as f:
        json.dump(
            output.to_dict(orient="records"),
            f,
            ensure_ascii=False,
            indent=2
        )

    print(f"완료: {len(ranking)}개 종목")


if __name__ == "__main__":
    main()

