
import FinanceDataReader as fdr
import json
import os
import re
import sys
import time

from concurrent.futures import ThreadPoolExecutor, as_completed

from naver_client import get_investor_data
from analyzer import normalize_rows


# ==========================================
# 설정
# ==========================================

MAX_RUNTIME = 23 * 60
TOTAL_SHARDS = 9

RAW_DIR = "data/raw"

# 작업당 종목 동시 요청
MAX_WORKERS = 2


# ==========================================
# 종목 코드 정규화
# ==========================================

def normalize_stock_code(value):

    code = str(value or "").strip().upper()

    if not re.fullmatch(r"[0-9A-Z]{6}", code):
        raise ValueError(f"잘못된 종목 코드: {code}")

    if code == "000000":
        raise ValueError(f"잘못된 종목 코드: {code}")

    return code


# ==========================================
# 개별 종목 수집
# ==========================================

def collect_stock(index, stock):

    name = str(stock.Name)

    try:

        code = normalize_stock_code(stock.Code)

        payload = get_investor_data(
            code,
            timeout=10,
            retries=2
        )

        rows = normalize_rows(
            payload,
            code,
            name,
            MARKET
        )

        return index, rows, True, code, name, None

    except Exception as e:

        return index, [], False, str(stock.Code), name, str(e)


# ==========================================
# 메인 수집
# ==========================================

def main():

    global MARKET

    if len(sys.argv) != 3:
        raise ValueError(
            "사용법: python collector_shard.py KOSPI 0"
        )

    market = sys.argv[1].upper()
    shard = int(sys.argv[2])

    MARKET = market

    start_time = time.monotonic()

    if market not in ("KOSPI", "KOSDAQ"):
        raise ValueError("Invalid market")

    if shard not in range(TOTAL_SHARDS):
        raise ValueError("Invalid shard")

    print(
        f"시작: {market}, 구간 {shard + 1}/{TOTAL_SHARDS}",
        flush=True
    )

    # ======================================
    # 종목 목록 조회
    # ======================================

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
    print(f"동시 요청: {MAX_WORKERS}개")

    # ======================================
    # 데이터 병렬 수집
    # ======================================

    records_by_index = {}

    failures = 0
    success = 0
    completed = 0

    stocks = list(
        subset.itertuples(index=False)
    )

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

        futures = {
            executor.submit(
                collect_stock,
                index,
                stock
            ): index

            for index, stock in enumerate(stocks)
        }

        for future in as_completed(futures):

            if time.monotonic() - start_time > MAX_RUNTIME:
                raise TimeoutError(
                    f"{market} shard {shard} 수집 시간 초과"
                )

            index = futures[future]

            try:

                (
                    result_index,
                    rows,
                    ok,
                    code,
                    name,
                    error
                ) = future.result()

                if ok:

                    records_by_index[result_index] = rows
                    success += 1

                else:

                    failures += 1

                    print(
                        f"[실패] {code} {name}: {error}",
                        flush=True
                    )

            except Exception as e:

                failures += 1

                print(
                    f"[작업 오류] index={index}: {e}",
                    flush=True
                )

            completed += 1

            if completed % 20 == 0 or completed == len(stocks):

                elapsed = int(
                    time.monotonic() - start_time
                )

                print(
                    f"[{market} {shard + 1}/{TOTAL_SHARDS}] "
                    f"{completed}/{len(stocks)} 완료 "
                    f"| 성공 {success} "
                    f"| 수집 "
                    f"{sum(len(v) for v in records_by_index.values())}행 "
                    f"| 실패 {failures} "
                    f"| 경과 {elapsed}초",
                    flush=True
                )

    # ======================================
    # 결과 병합
    # ======================================

    records = []

    for index in sorted(records_by_index):
        records.extend(records_by_index[index])

    # ======================================
    # 결과 저장
    # ======================================

    os.makedirs(
        RAW_DIR,
        exist_ok=True
    )

    output = (
        f"{RAW_DIR}/{market.lower()}_{shard}.json"
    )

    temp = output + ".tmp"

    try:

        with open(temp, "w", encoding="utf-8") as f:

            json.dump(
                records,
                f,
                ensure_ascii=False
            )

        # 저장 결과 검증
        with open(temp, "r", encoding="utf-8") as f:
            check_data = json.load(f)

        if not isinstance(check_data, list):
            raise ValueError("저장된 JSON 형식 오류")

        os.replace(temp, output)

    finally:

        if os.path.exists(temp):
            os.remove(temp)

    # ======================================
    # 완료
    # ======================================

    elapsed = time.monotonic() - start_time

    print(
        f"\n작업 완료: {output}\n"
        f"성공: {success}\n"
        f"수집 행: {len(records)}\n"
        f"실패: {failures}\n"
        f"소요 시간: {elapsed:.1f}초",
        flush=True
    )


if __name__ == "__main__":
    main()
