
import FinanceDataReader as fdr
import pandas as pd
import json
import os
import time
import requests
from datetime import datetime, timezone

from naver_client import get_investor_data
from analyzer import normalize_rows, analyze

MAX_RUNTIME = 16 * 60
REQUEST_TIMEOUT = 10
MAX_FAILURES = 30

START_TIME = time.monotonic()


def remaining_time():
    return MAX_RUNTIME - (
        time.monotonic() - START_TIME
    )


def collect_market(market):
    print(f"\n[{market}] 종목 목록 조회")

    listing = fdr.StockListing(market)

    if listing.empty:
        raise RuntimeError(
            f"{market} 종목 목록 조회 실패"
        )

    records = []
    failures = 0
    total = len(listing)

    for index, stock in enumerate(
        listing.itertuples(index=False),
        start=1
    ):
        if remaining_time() <= 0:
            raise TimeoutError(
                "전체 수집 시간 제한 도달"
            )

        code = str(getattr(stock, "Code")).zfill(6)
        name = str(getattr(stock, "Name"))

        try:
            payload = get_investor_data(
                code,
                timeout=REQUEST_TIMEOUT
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

            if failures >= MAX_FAILURES:
                raise RuntimeError(
                    "연속 실패 한도 도달. "
                    "API 응답 상태를 확인하세요."
                )

        if index % 50 == 0 or index == total:
            print(
                f"[{market}] {index}/{total} "
                f"완료 | 실패 {failures} | "
                f"남은 시간 {remaining_time():.0f}초",
                flush=True
            )

    if failures:
        print(
            f"[{market}] 총 실패: {failures}"
        )

    return records


def main():
    all_records = []

    for market in ["KOSPI", "KOSDAQ"]:
        if remaining_time() <= 0:
            raise TimeoutError("수집 시간 초과")

        records = collect_market(market)
        all_records.extend(records)

    ranking = analyze(all_records)

    if ranking.empty:
        raise RuntimeError(
            "분석 결과가 없습니다. 기존 파일을 보존합니다."
        )

    os.makedirs("data", exist_ok=True)

    output = ranking.copy()

    output["dates"] = output["dates"].apply(
        lambda x: list(x)
    )

    output["updated_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    temp_file = "data/ranking.json.tmp"
    final_file = "data/ranking.json"

    with open(
        temp_file,
        "w",
        encoding="utf-8"
    ) as f:
        json.dump(
            output.to_dict(orient="records"),
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temp_file, final_file)

    print(
        f"\n수집 성공: {len(ranking)}개 종목",
        flush=True
    )


if __name__ == "__main__":
    main()
