
import json
import time
import threading
import requests
import argparse

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

from naver_client import normalize_code


# ==========================================
# 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

RANKING_FILE = BASE_DIR / "data" / "ranking.json"
OUTPUT_FILE = BASE_DIR / "data" / "realtime_prices.json"
FAILURE_FILE = BASE_DIR / "data" / "realtime_price_failures.json"

REALTIME_URL = "https://polling.finance.naver.com/api/realtime"

KST = ZoneInfo("Asia/Seoul")

# 우선 6개 동시 요청으로 안정성 확보
MAX_WORKERS = 6

REQUEST_TIMEOUT = 10

# 최초 요청 실패 시 추가 재시도 횟수
RETRIES = 1

_thread_local = threading.local()


# ==========================================
# 한국 시간
# ==========================================

def now_korea():
    return datetime.now(KST).isoformat(timespec="seconds")


# ==========================================
# Session 재사용
# ==========================================

def get_session():

    if not hasattr(_thread_local, "session"):

        session = requests.Session()

        session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": "https://m.stock.naver.com/"
        })

        _thread_local.session = session

    return _thread_local.session


# ==========================================
# JSON 안전 저장
# ==========================================

def save_json(path, data):

    path.parent.mkdir(parents=True, exist_ok=True)

    temp_path = path.with_suffix(path.suffix + ".tmp")

    with open(temp_path, "w", encoding="utf-8") as f:

        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )

    temp_path.replace(path)


# ==========================================
# 종목코드 추출
# ==========================================

def extract_codes():

    if not RANKING_FILE.exists():
        raise FileNotFoundError(
            f"ranking.json 파일 없음: {RANKING_FILE}"
        )

    with open(RANKING_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError("ranking.json 형식이 배열이 아닙니다.")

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

                raw_code = value.get(key)

                if raw_code:

                    try:
                        codes.add(normalize_code(raw_code))
                    except ValueError:
                        pass

            for child in value.values():

                if isinstance(child, (dict, list)):
                    scan(child)

    scan(data)

    result = sorted(codes)

    if not result:
        raise ValueError(
            "ranking.json에서 종목 코드를 찾지 못했습니다."
        )

    return result


# ==========================================
# 네이버 단일 종목 API 조회
# ==========================================

def request_stock(code):

    params = {
        "query": f"SERVICE_ITEM:{code}"
    }

    last_error = None

    for attempt in range(RETRIES + 1):

        try:

            response = get_session().get(
                REALTIME_URL,
                params=params,
                timeout=(4, REQUEST_TIMEOUT)
            )

            response.raise_for_status()

            data = response.json()

            if not isinstance(data, dict):
                raise ValueError("API 응답 형식 오류")

            if data.get("resultCode") != "success":
                raise ValueError("네이버 API 응답 실패")

            result = data.get("result", {})

            for area in result.get("areas", []):

                for item in area.get("datas", []):

                    if item.get("cd") == code:

                        return item, result.get(
                            "pollingInterval", 7000
                        )

            raise ValueError(
                f"응답에 종목 데이터 없음: {code}"
            )

        except Exception as e:

            last_error = e

            if attempt < RETRIES:

                # 서버 제한이나 일시적 오류에 대비
                status = getattr(
                    getattr(e, "response", None),
                    "status_code",
                    None
                )

                if status == 429:
                    time.sleep(2)
                elif status and status >= 500:
                    time.sleep(1)
                else:
                    time.sleep(0.5)

    raise RuntimeError(str(last_error))


# ==========================================
# 주가 데이터 변환
# ==========================================

def normalize_stock(item, polling_interval):

    code = normalize_code(item.get("cd"))

    price = item.get("nv")
    previous_close = item.get("pcv")

    if price is None or previous_close is None:
        raise ValueError(f"가격 데이터 없음: {code}")

    price = int(price)
    previous_close = int(previous_close)

    if price <= 0 or previous_close <= 0:
        raise ValueError(f"잘못된 가격: {code}")

    change = price - previous_close

    return {
        "code": code,
        "name": item.get("nm", code),
        "price": price,
        "previous_close": previous_close,
        "change": change,
        "change_rate": round(
            change / previous_close * 100,
            2
        ),
        "market_status": item.get("ms"),
        "accumulated_volume": item.get("aq"),
        "polling_interval": polling_interval,
        "fetched_at": now_korea()
    }


# ==========================================
# 종목별 수집
# ==========================================

def collect_one(code):

    try:

        item, polling_interval = request_stock(code)

        stock = normalize_stock(
            item,
            polling_interval
        )

        return {
            "success": True,
            "code": code,
            "data": stock,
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
# 전체 종목 수집
# ==========================================

def collect_all(codes, workers=MAX_WORKERS):

    total = len(codes)

    success_data = {}
    failures = {}

    started = time.perf_counter()

    completed = 0

    print("=" * 55)
    print("네이버 실시간 주가 최적화 병렬 수집")
    print("=" * 55)

    print("전체 종목:", total)
    print("동시 요청:", workers)
    print("재시도:", RETRIES)

    # ======================================
    # 1차 병렬 수집
    # ======================================

    with ThreadPoolExecutor(
        max_workers=workers
    ) as executor:

        futures = {
            executor.submit(collect_one, code): code
            for code in codes
        }

        for future in as_completed(futures):

            completed += 1

            code = futures[future]

            try:
                result = future.result()

                if result["success"]:

                    success_data[code] = result["data"]

                else:

                    failures[code] = result["error"]

            except Exception as e:

                failures[code] = str(e)

            if completed % 25 == 0 or completed == total:

                print(
                    f"[수집 {completed}/{total}] "
                    f"성공 {len(success_data)} "
                    f"실패 {len(failures)}",
                    flush=True
                )

    # ======================================
    # 2차 실패 종목만 재조회
    # ======================================

    if failures:

        retry_codes = list(failures.keys())

        print(
            f"\n실패 종목 재조회: {len(retry_codes)}개",
            flush=True
        )

        retry_failures = {}

        with ThreadPoolExecutor(
            max_workers=max(2, workers // 2)
        ) as executor:

            futures = {
                executor.submit(
                    collect_one,
                    code
                ): code

                for code in retry_codes
            }

            retry_completed = 0

            for future in as_completed(futures):

                retry_completed += 1

                code = futures[future]

                try:

                    result = future.result()

                    if result["success"]:

                        success_data[code] = result["data"]

                        failures.pop(code, None)

                    else:

                        retry_failures[code] = result["error"]

                except Exception as e:

                    retry_failures[code] = str(e)

                if (
                    retry_completed % 25 == 0
                    or retry_completed == len(retry_codes)
                ):

                    print(
                        f"[재조회 {retry_completed}/{len(retry_codes)}] "
                        f"성공 {len(success_data)} "
                        f"실패 {len(retry_failures)}",
                        flush=True
                    )

        failures = retry_failures

    # ======================================
    # 정렬
    # ======================================

    stocks = sorted(
        success_data.values(),
        key=lambda x: x["code"]
    )

    failure_list = [
        {
            "code": code,
            "error": error,
            "failed_at": now_korea()
        }
        for code, error in sorted(failures.items())
    ]

    elapsed = round(
        time.perf_counter() - started,
        2
    )

    # ======================================
    # 결과 저장
    # ======================================

    output = {
        "updated_at": now_korea(),
        "total": total,
        "success": len(stocks),
        "failed": len(failure_list),
        "elapsed_seconds": elapsed,
        "stocks": stocks
    }

    save_json(OUTPUT_FILE, output)

    failure_output = {
        "updated_at": now_korea(),
        "total_failures": len(failure_list),
        "failures": failure_list
    }

    save_json(FAILURE_FILE, failure_output)

    # ======================================
    # 최종 결과
    # ======================================

    success_count = len(stocks)
    failure_count = len(failure_list)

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

    print(f"성공률: {success_rate:.2f}%")
    print(f"소요 시간: {elapsed}초")

    print("결과 파일:", OUTPUT_FILE)
    print("실패 파일:", FAILURE_FILE)

    if failure_count:
        print("\n실패 종목 목록:")

        for item in failure_list:
            print(
                item["code"],
                item["error"]
            )


# ==========================================
# 실행
# ==========================================

def main():

    parser = argparse.ArgumentParser(
        description="네이버 전체 종목 실시간 주가 수집"
    )

    parser.add_argument(
        "--workers",
        type=int,
        default=MAX_WORKERS,
        help="동시 요청 수 (기본 6)"
    )

    args = parser.parse_args()

    if not 1 <= args.workers <= 10:
        parser.error("--workers는 1~10 사이여야 합니다.")

    print("\nranking.json 분석 중...")

    codes = extract_codes()

    print(
        f"ranking.json 종목코드 확보: {len(codes)}개"
    )

    collect_all(
        codes,
        workers=args.workers
    )


if __name__ == "__main__":
    main()
