
import os
import json
import time
import argparse

from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from naver_client import (
    normalize_code,
    request_json
)


# ==========================================
# 설정
# ==========================================

REALTIME_URL = (
    "https://polling.finance.naver.com/api/realtime"
)

KST = ZoneInfo("Asia/Seoul")

BASE_DIR = Path(__file__).resolve().parent

INPUT_FILE = BASE_DIR / "data" / "ranking.json"

OUTPUT_FILE = (
    BASE_DIR / "data" / "realtime_prices.json"
)

FAILURE_FILE = (
    BASE_DIR / "data" / "realtime_price_failures.json"
)

DEFAULT_BATCH_SIZE = 30

REQUEST_TIMEOUT = 15
REQUEST_RETRIES = 2

# 요청 사이의 짧은 대기
BATCH_DELAY = 0.2


# ==========================================
# 현재 시각
# ==========================================

def now_korea():

    return datetime.now(
        KST
    ).isoformat(timespec="seconds")


# ==========================================
# JSON 안전 저장
# ==========================================

def save_json(path, data):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temp_path = path.with_suffix(
        path.suffix + ".tmp"
    )

    with open(
        temp_path,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(
        temp_path,
        path
    )


# ==========================================
# 기존 랭킹 데이터 읽기
# ==========================================

def load_stock_codes(path=INPUT_FILE):

    if not path.exists():

        raise FileNotFoundError(
            f"랭킹 파일을 찾을 수 없습니다: {path}"
        )

    with open(
        path,
        "r",
        encoding="utf-8"
    ) as f:

        data = json.load(f)

    if isinstance(data, dict):

        rows = data.get("data", [])

        if not rows:
            rows = data.get("stocks", [])

    elif isinstance(data, list):

        rows = data

    else:

        raise ValueError(
            "ranking.json 데이터 형식 오류"
        )

    codes = []
    seen = set()

    for row in rows:

        if not isinstance(row, dict):
            continue

        raw_code = row.get("code")

        if not raw_code:
            continue

        try:

            code = normalize_code(raw_code)

        except ValueError:

            continue

        if code in seen:
            continue

        seen.add(code)

        codes.append(code)

    return codes


# ==========================================
# 네이버 배치 조회 문자열 생성
# ==========================================

def build_batch_query(codes):

    normalized = []

    for code in codes:

        normalized.append(
            normalize_code(code)
        )

    return "|".join(
        f"SERVICE_ITEM:{code}"
        for code in normalized
    )


# ==========================================
# 실시간 응답 데이터 변환
# ==========================================

def parse_realtime_item(item):

    code = item.get("cd")

    if not code:
        return None

    try:

        code = normalize_code(code)

        price = int(item["nv"])

        previous_close = item.get("pcv")

        if previous_close is None:
            previous_close = item.get("sv")

        previous_close = int(previous_close)

    except (
        ValueError,
        TypeError,
        KeyError
    ):

        return None

    if price <= 0 or previous_close <= 0:
        return None

    change = price - previous_close

    change_rate = (
        change / previous_close
    ) * 100

    return {

        "code": code,

        "name": item.get(
            "nm",
            code
        ),

        "price": price,

        "previous_close": previous_close,

        "change": change,

        "change_rate": round(
            change_rate,
            2
        ),

        "market_status": item.get(
            "ms"
        ),

        "accumulated_volume": item.get(
            "aq"
        ),

        "accumulated_amount": item.get(
            "aa"
        ),

        "fetched_at": now_korea()

    }


# ==========================================
# 여러 종목 실시간 조회
# ==========================================

def get_realtime_batch(
    codes,
    timeout=REQUEST_TIMEOUT,
    retries=REQUEST_RETRIES
):

    if not codes:
        return {}

    query = build_batch_query(codes)

    data = request_json(
        REALTIME_URL,
        params={
            "query": query
        },
        timeout=timeout,
        retries=retries
    )

    if not isinstance(data, dict):

        raise ValueError(
            "네이버 API 응답 형식 오류"
        )

    if data.get("resultCode") != "success":

        raise RuntimeError(
            f"네이버 API 조회 실패: "
            f"{data.get('resultCode')}"
        )

    result = data.get(
        "result",
        {}
    )

    areas = result.get(
        "areas",
        []
    )

    if not isinstance(areas, list):

        raise ValueError(
            "API areas 데이터 형식 오류"
        )

    results = {}

    for area in areas:

        if not isinstance(area, dict):
            continue

        items = area.get(
            "datas",
            []
        )

        if not isinstance(items, list):
            continue

        for item in items:

            if not isinstance(item, dict):
                continue

            parsed = parse_realtime_item(
                item
            )

            if parsed is None:
                continue

            results[parsed["code"]] = parsed

    return results


# ==========================================
# 전체 종목 배치 수집
# ==========================================

def collect_all_realtime_prices(
    codes,
    batch_size=DEFAULT_BATCH_SIZE
):

    total = len(codes)

    if total == 0:

        print("수집할 종목이 없습니다.")

        return {}, []

    batch_size = max(
        1,
        int(batch_size)
    )

    total_batches = (
        total + batch_size - 1
    ) // batch_size

    results = {}
    failures = []

    start_time = time.time()

    print("=" * 55)
    print("네이버 전체 종목 실시간 주가 배치 수집")
    print("=" * 55)

    print(f"대상 종목: {total}")
    print(f"배치 크기: {batch_size}")
    print(f"전체 요청 예정: {total_batches}")

    for batch_index in range(total_batches):

        start = batch_index * batch_size

        end = min(
            start + batch_size,
            total
        )

        batch_codes = codes[start:end]

        batch_number = batch_index + 1

        batch_success = 0

        try:

            batch_results = get_realtime_batch(
                batch_codes
            )

            results.update(
                batch_results
            )

            batch_success = len(
                batch_results
            )

            # 응답에 없는 종목은 개별 실패로 기록
            for code in batch_codes:

                if code not in batch_results:

                    failures.append({

                        "code": code,

                        "reason": (
                            "API 응답에서 종목 데이터를 찾지 못함"
                        ),

                        "batch": batch_number,

                        "failed_at": now_korea()

                    })

        except Exception as e:

            for code in batch_codes:

                failures.append({

                    "code": code,

                    "reason": str(e),

                    "batch": batch_number,

                    "failed_at": now_korea()

                })

        print(
            f"[배치 {batch_number}/{total_batches}] "
            f"성공 {batch_success}/{len(batch_codes)} "
            f"| 누적 성공 {len(results)} "
            f"| 실패 {len(failures)}",
            flush=True
        )

        if batch_index < total_batches - 1:

            time.sleep(
                BATCH_DELAY
            )

    elapsed = round(
        time.time() - start_time,
        2
    )

    return results, failures, elapsed


# ==========================================
# 결과 저장
# ==========================================

def save_results(
    results,
    failures,
    total,
    elapsed
):

    price_list = sorted(
        results.values(),
        key=lambda x: x["code"]
    )

    success_count = len(
        price_list
    )

    failure_count = len(
        failures
    )

    report = {

        "updated_at": now_korea(),

        "total": total,

        "success": success_count,

        "failure": failure_count,

        "success_rate": round(
            success_count / total * 100,
            2
        ) if total else 0,

        "elapsed_seconds": elapsed,

        "prices": price_list

    }

    save_json(
        OUTPUT_FILE,
        report
    )

    failure_report = {

        "updated_at": now_korea(),

        "total_failures": failure_count,

        "failures": failures

    }

    save_json(
        FAILURE_FILE,
        failure_report
    )

    return report


# ==========================================
# 메인 실행
# ==========================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE
    )

    parser.add_argument(
        "--codes",
        type=str,
        default=""
    )

    args = parser.parse_args()

    print("=" * 55)
    print("네이버 실시간 주가 수집")
    print("=" * 55)

    # 테스트용 종목 직접 지정 지원
    if args.codes:

        codes = []

        for raw_code in args.codes.split(","):

            code = normalize_code(raw_code)

            if code not in codes:
                codes.append(code)

    else:

        codes = load_stock_codes()

    if not codes:

        raise RuntimeError(
            "수집 대상 종목이 없습니다."
        )

    results, failures, elapsed = (
        collect_all_realtime_prices(
            codes,
            batch_size=args.batch_size
        )
    )

    report = save_results(
        results,
        failures,
        len(codes),
        elapsed
    )

    print()
    print("=" * 55)
    print("실시간 주가 수집 완료")
    print("=" * 55)

    print(
        f"전체: {report['total']}"
    )

    print(
        f"성공: {report['success']}"
    )

    print(
        f"실패: {report['failure']}"
    )

    print(
        f"성공률: {report['success_rate']}%"
    )

    print(
        f"소요 시간: {elapsed}초"
    )

    print(
        f"결과 파일: {OUTPUT_FILE}"
    )

    print(
        f"실패 파일: {FAILURE_FILE}"
    )


# ==========================================
# 실행
# ==========================================


def test_new_batch_api():

    import requests

    url = (
        "https://polling.finance.naver.com"
        "/api/polling/domestic/stock"
    )

    params = {
        "itemCodes": "005930,000660,035420"
    }

    response = requests.get(
        url,
        params=params,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 Chrome/120.0.0.0 "
                "Safari/537.36"
            ),
            "Referer": "https://m.stock.naver.com/"
        },
        timeout=15
    )

    print("HTTP 상태:", response.status_code)
    print("응답 URL:", response.url)
    print("응답 내용:")
    print(response.text[:10000])


if __name__ == "__main__":

    test_new_batch_api()

