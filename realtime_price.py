
import argparse
import json
import time
import threading

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

from naver_client import normalize_code, request_json


# ==========================================
# 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

RANKING_FILE = BASE_DIR / "data" / "ranking.json"

OUTPUT_FILE = BASE_DIR / "data" / "realtime_prices.json"

FAILURE_FILE = BASE_DIR / "data" / "realtime_price_failures.json"

REALTIME_URL = (
    "https://polling.finance.naver.com/api/realtime"
)

KST = ZoneInfo("Asia/Seoul")

# API 부하 방지를 위해 최대 3개 동시 요청
MAX_WORKERS = 3

# 요청 타임아웃
REQUEST_TIMEOUT = 15

# 재시도 횟수
RETRIES = 1


# ==========================================
# 한국 시간
# ==========================================

def now_korea():

    return datetime.now(KST).isoformat(
        timespec="seconds"
    )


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

    with open(temp_path, "w", encoding="utf-8") as f:

        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )

    temp_path.replace(path)


# ==========================================
# ranking.json 종목코드 추출
# ==========================================

def extract_codes():

    if not RANKING_FILE.exists():

        raise FileNotFoundError(
            f"랭킹 파일 없음: {RANKING_FILE}"
        )

    with open(
        RANKING_FILE,
        "r",
        encoding="utf-8"
    ) as f:

        data = json.load(f)

    if not isinstance(data, list):

        raise ValueError(
            "ranking.json은 배열 형식이어야 합니다."
        )

    codes = set()

    def scan(value):

        if isinstance(value, list):

            for item in value:
                scan(item)

        elif isinstance(value, dict):

            for key in (
                "code",
                "stockCode",
                "itemCode",
                "item_code"
            ):

                if value.get(key):

                    try:

                        code = normalize_code(
                            value[key]
                        )

                        codes.add(code)

                    except ValueError:
                        pass

            for child in value.values():

                if isinstance(child, (dict, list)):
                    scan(child)

    scan(data)

    result = sorted(codes)

    if not result:

        raise ValueError(
            "ranking.json에서 종목코드를 찾지 못했습니다."
        )

    return result


# ==========================================
# 단일 종목 실시간 조회
# ==========================================

def get_realtime_price(code):

    code = normalize_code(code)

    params = {
        "query": f"SERVICE_ITEM:{code}"
    }

    data = request_json(
        REALTIME_URL,
        params=params,
        timeout=REQUEST_TIMEOUT,
        retries=RETRIES
    )

    if not isinstance(data, dict):

        raise ValueError("API 응답 형식 오류")

    if data.get("resultCode") != "success":

        raise RuntimeError(
            f"API 응답 실패: {code}"
        )

    result = data.get("result", {})

    stock_data = None

    for area in result.get("areas", []):

        for item in area.get("datas", []):

            if item.get("cd") == code:

                stock_data = item
                break

        if stock_data:
            break

    if not stock_data:

        raise ValueError(
            f"종목 데이터 없음: {code}"
        )

    price = stock_data.get("nv")

    previous_close = stock_data.get("pcv")

    if price is None or previous_close is None:

        raise ValueError(
            f"현재가 또는 전일 기준 가격 없음: {code}"
        )

    price = int(price)
    previous_close = int(previous_close)

    if price <= 0 or previous_close <= 0:

        raise ValueError(
            f"잘못된 가격 데이터: {code}"
        )

    change = price - previous_close

    change_rate = (
        change / previous_close * 100
    )

    return {

        "code": code,

        "name": stock_data.get(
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

        "market_status": stock_data.get(
            "ms"
        ),

        "accumulated_volume": stock_data.get(
            "aq"
        ),

        "polling_interval": result.get(
            "pollingInterval",
            7000
        ),

        "fetched_at": now_korea()
    }


# ==========================================
# 종목별 수집 작업
# ==========================================

def collect_one(code):

    try:

        result = get_realtime_price(code)

        return {
            "success": True,
            "code": code,
            "data": result,
            "error": None
        }

    except Exception as e:

        return {
            "success": False,
            "code": code,
            "data": None,
            "error": str(e)
        }


# ==========================================
# 전체 수집
# ==========================================

def collect_all(codes):

    total = len(codes)

    success_data = []
    failures = []

    started = time.perf_counter()

    print("=" * 55)
    print("네이버 실시간 주가 병렬 수집")
    print("=" * 55)

    print("대상 종목:", total)
    print("동시 요청:", MAX_WORKERS)

    completed = 0

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

        futures = {
            executor.submit(
                collect_one,
                code
            ): code

            for code in codes
        }

        for future in as_completed(futures):

            completed += 1

            result = future.result()

            if result["success"]:

                item = result["data"]

                success_data.append(item)

                print(
                    f"[성공 {completed}/{total}] "
                    f'{item["name"]}'
                    f'({item["code"]}) '
                    f'{item["price"]:,}원 '
                    f'{item["change_rate"]:+.2f}%',
                    flush=True
                )

            else:

                failures.append({

                    "code": result["code"],

                    "error": result["error"],

                    "failed_at": now_korea()

                })

                print(
                    f"[실패 {completed}/{total}] "
                    f'{result["code"]}: '
                    f'{result["error"]}',
                    flush=True
                )

    # 코드 순서로 정렬
    success_data.sort(
        key=lambda x: x["code"]
    )

    failures.sort(
        key=lambda x: x["code"]
    )

    elapsed = round(
        time.perf_counter() - started,
        2
    )

    # ======================================
    # 성공 데이터 저장
    # ======================================

    output = {

        "updated_at": now_korea(),

        "total": total,

        "success": len(success_data),

        "failed": len(failures),

        "elapsed_seconds": elapsed,

        "stocks": success_data
    }

    save_json(
        OUTPUT_FILE,
        output
    )

    # ======================================
    # 실패 데이터 저장
    # ======================================

    failure_output = {

        "updated_at": now_korea(),

        "total_failures": len(failures),

        "failures": failures
    }

    save_json(
        FAILURE_FILE,
        failure_output
    )

    # ======================================
    # 최종 결과
    # ======================================

    success_count = len(success_data)

    failure_count = len(failures)

    success_rate = (
        success_count / total * 100
        if total else 0
    )

    print("\n" + "=" * 55)
    print("실시간 주가 수집 완료")
    print("=" * 55)

    print("전체:", total)
    print("성공:", success_count)
    print("실패:", failure_count)

    print(
        f"성공률: {success_rate:.2f}%"
    )

    print(
        f"소요 시간: {elapsed}초"
    )

    print(
        "결과 파일:",
        OUTPUT_FILE
    )

    print(
        "실패 파일:",
        FAILURE_FILE
    )


# ==========================================
# 실행
# ==========================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--all",
        action="store_true",
        help="전체 종목 수집"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=30,
        help="테스트 종목 수"
    )

    args = parser.parse_args()

    try:

        codes = extract_codes()

        print(
            f"\nranking.json 종목코드 확보: {len(codes)}개"
        )

        if args.all:

            selected_codes = codes

        else:

            selected_codes = codes[
                :max(1, args.limit)
            ]

        collect_all(selected_codes)

    except Exception as e:

        print("\n프로그램 실행 실패:", e)

        raise


if __name__ == "__main__":

    main()
