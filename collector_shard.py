
import FinanceDataReader as fdr
import json
import os
import sys
import time

from naver_client import get_investor_data
from analyzer import normalize_rows

MAX_RUNTIME = 23 * 60
TOTAL_SHARDS = 9


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)

    temp = path + ".tmp"

    with open(temp, "w", encoding="utf-8") as f:
        json.dump(
            data,
            f,
            ensure_ascii=False
        )

    os.replace(temp, path)


def main():
    start_time = time.monotonic()

    if len(sys.argv) != 3:
        raise ValueError(
            "사용법: python collector_shard.py KOSPI 0"
        )

    market = sys.argv[1].upper()
    shard = int(sys.argv[2])

    if market not in ("KOSPI", "KOSDAQ"):
        raise ValueError("Invalid market")

    if shard not in range(TOTAL_SHARDS):
        raise ValueError("Invalid shard")

    print(
        f"시작: {market}, "
        f"구간 {shard + 1}/{TOTAL_SHARDS}",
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

    print(f"전체 종목: {len(listing)}")
    print(f"이번 작업: {len(subset)}")

    records = []
    failures = []
    completed = 0
    timed_out = False

    for index, stock in enumerate(
        subset.itertuples(index=False),
        start=1
    ):
        if time.monotonic() - start_time > MAX_RUNTIME:
            print("[시간 초과] 현재까지 결과 저장", flush=True)
            timed_out = True
            break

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
            completed += 1

        except Exception as e:
            failures.append({
                "code": code,
                "name": name,
                "error": str(e)
            })

            print(
                f"[실패] {code} {name}: {e}",
                flush=True
            )

        if index % 20 == 0 or index == len(subset):
            elapsed = time.monotonic() - start_time

            print(
                f"[{market} {shard + 1}/{TOTAL_SHARDS}] "
                f"{index}/{len(subset)} "
                f"| 성공 {completed} "
                f"| 실패 {len(failures)} "
                f"| 경과 {elapsed:.0f}초",
                flush=True
            )

    output = (
        f"data/raw/{market.lower()}_{shard}.json"
    )

    failure_output = (
        f"data/raw/{market.lower()}_{shard}_failures.json"
    )

    save_json(output, records)
    save_json(failure_output, failures)

    elapsed = time.monotonic() - start_time

    print("\n========== 수집 결과 ==========")
    print(f"시장: {market}")
    print(f"구간: {shard + 1}/{TOTAL_SHARDS}")
    print(f"성공 종목: {completed}")
    print(f"실패 종목: {len(failures)}")
    print(f"수집 행: {len(records)}")
    print(f"소요 시간: {elapsed:.1f}초")
    print(f"저장 파일: {output}")

    if timed_out:
        raise TimeoutError(
            "작업 시간 초과. 부분 수집 결과를 저장했습니다."
        )


if __name__ == "__main__":
    main()
