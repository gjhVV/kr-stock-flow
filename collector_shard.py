
import FinanceDataReader as fdr
import json
import os
import sys
import time

from naver_client import get_investor_data
from analyzer import normalize_rows

MAX_RUNTIME = 23 * 60
TOTAL_SHARDS = 9


def main():

    if len(sys.argv) != 3:
        raise ValueError(
            "사용법: python collector_shard.py KOSPI 0"
        )

    market = sys.argv[1].upper()
    shard = int(sys.argv[2])

    start_time = time.monotonic()

    if market not in ("KOSPI", "KOSDAQ"):
        raise ValueError("Invalid market")

    if shard not in range(TOTAL_SHARDS):
        raise ValueError("Invalid shard")

    print(
        f"시작: {market}, 구간 {shard + 1}/{TOTAL_SHARDS}",
        flush=True
    )

    listing = fdr.StockListing(market)

    if listing.empty:
        raise RuntimeError(
            f"{market} 종목 목록 조회 실패"
        )

    start = len(listing) * shard // TOTAL_SHARDS
    end = len(listing) * (shard + 1) // TOTAL_SHARDS

    subset = listing.iloc[start:end]

    print(f"전체 종목: {len(listing)}개")
    print(f"이번 작업: {len(subset)}개")

    records = []
    failures = 0

    for index, stock in enumerate(
        subset.itertuples(index=False),
        start=1
    ):

        if time.monotonic() - start_time > MAX_RUNTIME:
            raise TimeoutError(
                f"{market} shard {shard} 수집 시간 초과"
            )

        code = str(stock.Code).zfill(6)
        name = str(stock.Name)

        try:

            payload = get_investor_data(
                code,
                timeout=10,
                retries=2
            )

            rows = normalize_rows(
                payload,
                code,
                name,
                market
            )

            records.extend(rows)

        except Exception as e:

            failures += 1

            print(
                f"[실패] {code} {name}: {e}",
                flush=True
            )

        if index % 20 == 0 or index == len(subset):

            elapsed = int(
                time.monotonic() - start_time
            )

            print(
                f"[{market} {shard + 1}/{TOTAL_SHARDS}] "
                f"{index}/{len(subset)} 완료 "
                f"| 수집 {len(records)}행 "
                f"| 실패 {failures} "
                f"| 경과 {elapsed}초",
                flush=True
            )

    os.makedirs("data/raw", exist_ok=True)

    output = (
        f"data/raw/{market.lower()}_{shard}.json"
    )

    temp = output + ".tmp"

    with open(temp, "w", encoding="utf-8") as f:

        json.dump(
            records,
            f,
            ensure_ascii=False
        )

    os.replace(temp, output)

    print(
        f"작업 완료: {output}\n"
        f"수집 행: {len(records)}\n"
        f"실패: {failures}",
        flush=True
    )


if __name__ == "__main__":
    main()
