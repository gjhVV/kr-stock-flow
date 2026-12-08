
import FinanceDataReader as fdr
import json
import os
import re
import sys
import time

from concurrent.futures import ThreadPoolExecutor, as_completed

from naver_client import get_investor_data
from analyzer import normalize_rows, find_rows, get_date


# ==========================================
# 설정
# ==========================================

MAX_RUNTIME = 23 * 60
TOTAL_SHARDS = 9
MAX_WORKERS = 2

RAW_DIR = "data/raw"

MARKET = None


# ==========================================
# 종목 코드 검증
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
            timeout=15,
            retries=2
        )

        # API 거래일 확인
        api_dates = sorted({
            str(get_date(row))[:10].replace("-", "")
            for row in find_rows(payload)
            if get_date(row)
        })

        if not api_dates:
            raise ValueError("API 거래일 데이터 없음")

        # 데이터 정규화
        rows = normalize_rows(
            payload,
            code,
            name,
            MARKET
        )

        if not rows:
            raise ValueError("정규화된 투자자 데이터 없음")

        latest_date = api_dates[-1]

        # 최신 거래일 데이터가 정규화되었는지 확인
        normalized_dates = {
            str(row["date"]).replace("-", "")
            for row in rows
        }

        if latest_date not in normalized_dates:
            raise ValueError(
                f"최신 거래일 데이터 누락: {latest_date}"
            )

        return (
            index,
            rows,
            True,
            code,
            name,
            None
        )

    except Exception as e:

        return (
            index,
            [],
            False,
            str(stock.Code),
            name,
            str(e)
        )


# ==========================================
# 안전한 JSON 저장
# ==========================================

def save_json(path, records):

    os.makedirs(
        os.path.dirname(path),
        exist_ok=True
    )

    temp = path + ".tmp"

    try:

        with open(
            temp,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                records,
                f,
                ensure_ascii=False,
                allow_nan=False
            )

            f.flush()
            os.fsync(f.fileno())

        with open(
            temp,
            "r",
            encoding="utf-8"
        ) as f:

            check = json.load(f)

        if not isinstance(check, list):
            raise ValueError("JSON 형식 오류")

        if len(check) != len(records):
            raise ValueError("저장 행 개수 불일치")

        os.replace(temp, path)

    finally:

        if os.path.exists(temp):
            os.remove(temp)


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

    try:
        shard = int(sys.argv[2])
    except ValueError:
        raise ValueError("구간 번호는 정수여야 합니다.")

    MARKET = market

    if market not in ("KOSPI", "KOSDAQ"):
        raise ValueError("Invalid market")

    if shard not in range(TOTAL_SHARDS):
        raise ValueError("Invalid shard")

    start_time = time.monotonic()

    print("=" * 55)
    print(f"수집 시작: {market}")
    print(f"구간: {shard + 1}/{TOTAL_SHARDS}")
    print("=" * 55, flush=True)

    # ======================================
    # 종목 목록
    # ======================================

    listing = fdr.StockListing(market)

    if listing is None or listing.empty:
        raise RuntimeError(
            f"{market} 종목 목록 조회 실패"
        )

    start = len(listing) * shard // TOTAL_SHARDS
    end = len(listing) * (shard + 1) // TOTAL_SHARDS

    subset = listing.iloc[start:end]

    stocks = list(
        subset.itertuples(index=False)
    )

    print(f"전체 종목: {len(listing):,}")
    print(f"이번 구간: {len(stocks):,}")
    print(f"동시 요청: {MAX_WORKERS}", flush=True)

    # ======================================
    # 병렬 수집
    # ======================================

    records_by_index = {}

    failures = []
    success = 0
    completed = 0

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

                    failures.append({
                        "code": code,
                        "name": name,
                        "error": error
                    })

                    print(
                        f"[실패] {code} {name}: {error}",
                        flush=True
                    )

            except Exception as e:

                failures.append({
                    "code": "",
                    "name": "",
                    "error": str(e)
                })

            completed += 1

            if (
                completed % 20 == 0
                or completed == len(stocks)
            ):

                elapsed = int(
                    time.monotonic() - start_time
                )

                total_rows = sum(
                    len(v)
                    for v in records_by_index.values()
                )

                print(
                    f"[{market} {shard + 1}/{TOTAL_SHARDS}] "
                    f"{completed}/{len(stocks)} "
                    f"| 성공 {success} "
                    f"| 수집 {total_rows:,}행 "
                    f"| 실패 {len(failures)} "
                    f"| 경과 {elapsed}초",
                    flush=True
                )

    # ======================================
    # 결과 병합
    # ======================================

    records = []

    for index in sorted(records_by_index):
        records.extend(records_by_index[index])

    if not records:
        raise RuntimeError(
            "수집 결과가 없습니다. 기존 파일은 유지합니다."
        )

    # ======================================
    # 결과 저장
    # ======================================

    os.makedirs(
        RAW_DIR,
        exist_ok=True
    )

    output = os.path.join(
        RAW_DIR,
        f"{market.lower()}_{shard}.json"
    )

    save_json(output, records)

    # ======================================
    # 실패 종목 기록
    # ======================================

    failure_file = os.path.join(
        RAW_DIR,
        f"{market.lower()}_{shard}_failures.json"
    )

    save_json(
        failure_file,
        failures
    )

    # ======================================
    # 최신 거래일 확인
    # ======================================

    dates = sorted({
        row["date"]
        for row in records
    })

    elapsed = time.monotonic() - start_time

    print("\n" + "=" * 55)
    print("수집 완료")
    print("=" * 55)

    print(f"시장: {market}")
    print(f"구간: {shard}")
    print(f"전체 종목: {len(stocks):,}")
    print(f"성공 종목: {success:,}")
    print(f"실패 종목: {len(failures):,}")
    print(f"수집 행: {len(records):,}")
    print(f"최신 거래일: {dates[-1]}")
    print(f"저장 파일: {output}")
    print(f"실패 기록: {failure_file}")
    print(f"소요 시간: {elapsed:.1f}초")
    print("=" * 55)


if __name__ == "__main__":
    main()
