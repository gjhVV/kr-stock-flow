
import argparse
import json
import time
import threading
import requests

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

# 한 요청에 포함할 종목 수
BATCH_SIZE = 30

# 동시 요청 수
MAX_WORKERS = 3

REQUEST_TIMEOUT = 15
RETRIES = 1

# 실패 종목 개별 재조회
RETRY_FAILED_INDIVIDUALLY = True

_thread_local = threading.local()


# ==========================================
# 세션
# ==========================================

def get_session():

    if not hasattr(_thread_local, "session"):

        session = requests.Session()

        session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 Chrome/120.0.0.0 "
                "Safari/537.36"
            ),
            "Referer": "https://m.stock.naver.com/"
        })

        _thread_local.session = session

    return _thread_local.session


# ==========================================
# 시간
# ==========================================

def now_korea():

    return datetime.now(KST).isoformat(
        timespec="seconds"
    )


# ==========================================
# JSON 저장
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
# 종목코드 추출
# ==========================================

def extract_codes():

    if not RANKING_FILE.exists():
        raise FileNotFoundError(RANKING_FILE)

    with open(
        RANKING_FILE,
        "r",
        encoding="utf-8"
    ) as f:

        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError("ranking.json 형식 오류")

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
                        codes.add(
                            normalize_code(value[key])
                        )
                    except ValueError:
                        pass

            for child in value.values():

                if isinstance(child, (dict, list)):
                    scan(child)

    scan(data)

    result = sorted(codes)

    if not result:
        raise ValueError("종목코드가 없습니다.")

    return result


# ==========================================
# 시세 데이터 변환
# ==========================================

def parse_stock(item, polling_interval):

    code = normalize_code(item.get("cd"))

    price = item.get("nv")
    previous_close = item.get("pcv")

    if price is None or previous_close is None:
        raise ValueError("가격 정보 없음")

    price = int(price)
    previous_close = int(previous_close)

    if price <= 0 or previous_close <= 0:
        raise ValueError("잘못된 가격")

    change = price - previous_close

    change_rate = change / previous_close * 100

    return {
        "code": code,
        "name": item.get("nm", code),
        "price": price,
        "previous_close": previous_close,
        "change": change,
        "change_rate": round(change_rate, 2),
        "market_status": item.get("ms"),
        "accumulated_volume": item.get("aq"),
        "polling_interval": polling_interval,
        "fetched_at": now_korea()
    }


# ==========================================
# 다중 종목 API 조회
# ==========================================

def get_realtime_batch(codes):

    query = ",".join(
        f"SERVICE_ITEM:{code}"
        for code in codes
    )

    session = get_session()

    response = session.get(
        REALTIME_URL,
        params={"query": query},
        timeout=(5, REQUEST_TIMEOUT)
    )

    response.raise_for_status()

    data = response.json()

    if not isinstance(data, dict):
        raise ValueError("API 응답 형식 오류")

    if data.get("resultCode") != "success":
        raise RuntimeError("네이버 API 응답 실패")

    result = data.get("result", {})

    polling_interval = result.get(
        "pollingInterval", 7000
    )

    stock_map = {}

    for area in result.get("areas", []):

        for item in area.get("datas", []):

            code = item.get("cd")

            if code not in codes:
                continue

            try:

                stock_map[code] = parse_stock(
                    item,
                    polling_interval
                )

            except Exception:
                continue

    return stock_map


# ==========================================
# 배치 수집
# ==========================================

def collect_batch(batch):

    last_error = None

    for attempt in range(RETRIES + 1):

        try:

            return {
                "success": True,
                "codes": batch,
                "data": get_realtime_batch(batch),
                "error": None
            }

        except Exception as e:

            last_error = str(e)

            if attempt < RETRIES:
                time.sleep(attempt + 1)

    return {
        "success": False,
        "codes": batch,
        "data": {},
        "error": last_error
    }


# ==========================================
# 개별 종목 재조회
# ==========================================

def collect_single(code):

    result = collect_batch([code])

    return result


# ==========================================
# 전체 수집
# ==========================================

def collect_all(codes):

    total = len(codes)

    batches = [
        codes[i:i + BATCH_SIZE]
        for i in range(0, total, BATCH_SIZE)
    ]

    success_data = {}
    failures = {}

    started = time.perf_counter()

    print("=" * 55)
    print("네이버 실시간 주가 배치 수집")
    print("=" * 55)

    print("전체 종목:", total)
    print("배치 크기:", BATCH_SIZE)
    print("전체 요청 예정:", len(batches))
    print("동시 요청:", MAX_WORKERS)

    completed = 0

    # --------------------------------------
    # 1차 배치 조회
    # --------------------------------------

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

        futures = {
            executor.submit(
                collect_batch,
                batch
            ): batch

            for batch in batches
        }

        for future in as_completed(futures):

            completed += 1

            result = future.result()

            if result["success"]:

                success_data.update(
                    result["data"]
                )

            else:

                for code in result["codes"]:
                    failures[code] = result["error"]

            print(
                f"[배치 {completed}/{len(batches)}] "
                f"성공 {len(result['data'])}/"
                f"{len(result['codes'])} "
                f"| 누적 성공 {len(success_data)} "
                f"| 누적 실패 {total - len(success_data)}",
                flush=True
            )

    # --------------------------------------
    # 2차 누락 종목 개별 조회
    # --------------------------------------

    missing_codes = [
        code for code in codes
        if code not in success_data
    ]

    if RETRY_FAILED_INDIVIDUALLY and missing_codes:

        print()
        print("누락 종목 개별 재조회:", len(missing_codes))

        with ThreadPoolExecutor(
            max_workers=MAX_WORKERS
        ) as executor:

            futures = {
                executor.submit(
                    collect_single,
                    code
                ): code

                for code in missing_codes
            }

            retry_completed = 0

            for future in as_completed(futures):

                retry_completed += 1

                code = futures[future]

                try:

                    result = future.result()

                    if result["success"] and code in result["data"]:

                        success_data[code] = result["data"][code]

                        failures.pop(code, None)

                    else:

                        failures[code] = (
                            result["error"]
                            or "종목 데이터 없음"
                        )

                except Exception as e:

                    failures[code] = str(e)

                if retry_completed % 20 == 0 or retry_completed == len(missing_codes):

                    print(
                        f"[재조회 {retry_completed}/"
                        f"{len(missing_codes)}] "
                        f"성공 {len(success_data)} "
                        f"실패 {total - len(success_data)}",
                        flush=True
                    )

    # --------------------------------------
    # 결과 정리
    # --------------------------------------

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

    success_count = len(stocks)
    failure_count = total - success_count

    # --------------------------------------
    # 성공 JSON 저장
    # --------------------------------------

    output = {
        "updated_at": now_korea(),
        "total": total,
        "success": success_count,
        "failed": failure_count,
        "elapsed_seconds": elapsed,
        "stocks": stocks
    }

    save_json(
        OUTPUT_FILE,
        output
    )

    # --------------------------------------
    # 실패 JSON 저장
    # --------------------------------------

    failure_output = {
        "updated_at": now_korea(),
        "total_failures": failure_count,
        "failures": failure_list
    }

    save_json(
        FAILURE_FILE,
        failure_output
    )

    # --------------------------------------
    # 최종 결과
    # --------------------------------------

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


# ==========================================
# 실행
# ==========================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="테스트용 종목 수. 0이면 전체"
    )

    args = parser.parse_args()

    codes = extract_codes()

    print(
        f"\nranking.json 종목코드 확보: {len(codes)}개"
    )

    if args.limit > 0:

        codes = codes[:args.limit]

        print(
            f"테스트 모드: {len(codes)}개"
        )

    collect_all(codes)


if __name__ == "__main__":

    main()
