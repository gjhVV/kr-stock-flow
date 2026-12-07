
import argparse
import json
import math
import random
import threading
import time
import requests

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed
from requests.adapters import HTTPAdapter

from naver_client import normalize_code


# ==========================================
# 기본 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

DATA_DIR = BASE_DIR / "data"

RANKING_FILE = DATA_DIR / "ranking.json"

OUTPUT_FILE = DATA_DIR / "realtime_prices.json"

FAILURE_FILE = DATA_DIR / "realtime_price_failures.json"

BACKUP_FILE = DATA_DIR / "realtime_prices_backup.json"

REALTIME_URL = "https://polling.finance.naver.com/api/realtime"

KST = ZoneInfo("Asia/Seoul")

MAX_WORKERS = 8
MAX_ALLOWED_WORKERS = 8

REQUEST_TIMEOUT = 12

RETRIES = 2

PROGRESS_INTERVAL = 25

RETRY_WORKERS_DIVISOR = 2

_thread_local = threading.local()


# ==========================================
# 한국 시간
# ==========================================

def now_korea():

    return datetime.now(KST).isoformat(
        timespec="seconds"
    )


# ==========================================
# 안전한 숫자 변환
# ==========================================

def safe_int(value):

    try:

        if value is None:
            return None

        result = float(
            str(value).replace(",", "").strip()
        )

        if not math.isfinite(result):
            return None

        return int(result)

    except (ValueError, TypeError):

        return None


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

        adapter = HTTPAdapter(

            pool_connections=MAX_WORKERS,

            pool_maxsize=MAX_WORKERS,

            max_retries=0

        )

        session.mount("https://", adapter)

        _thread_local.session = session

    return _thread_local.session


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
            indent=2,
            allow_nan=False
        )

    temp_path.replace(path)


# ==========================================
# 기존 데이터 로드
# ==========================================

def load_previous_data():

    if not OUTPUT_FILE.exists():
        return {}

    try:

        with open(
            OUTPUT_FILE,
            "r",
            encoding="utf-8"
        ) as f:

            data = json.load(f)

        stocks = data.get("stocks", [])

        result = {}

        for stock in stocks:

            if not isinstance(stock, dict):
                continue

            code = stock.get("code")

            if code:
                result[str(code)] = stock

        return result

    except Exception as e:

        print(
            f"[경고] 기존 주가 데이터 로드 실패: {e}"
        )

        return {}


# ==========================================
# 종목코드 추출
# ==========================================

def extract_codes():

    if not RANKING_FILE.exists():

        raise FileNotFoundError(
            f"ranking.json 없음: {RANKING_FILE}"
        )

    with open(
        RANKING_FILE,
        "r",
        encoding="utf-8"
    ) as f:

        data = json.load(f)

    if not isinstance(data, list):

        raise ValueError(
            "ranking.json 최상위 구조가 리스트가 아닙니다."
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

                raw_code = value.get(key)

                if raw_code is None:
                    continue

                try:

                    code = normalize_code(raw_code)

                    if code:
                        codes.add(code)

                except (ValueError, TypeError):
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
# 네이버 API 조회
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

                timeout=(
                    5,
                    REQUEST_TIMEOUT
                )

            )

            if response.status_code == 429:

                raise requests.HTTPError(
                    "HTTP 429 요청 제한"
                )

            response.raise_for_status()

            data = response.json()

            if not isinstance(data, dict):

                raise ValueError(
                    "API 응답 형식 오류"
                )

            if data.get("resultCode") != "success":

                raise ValueError(
                    "네이버 API 응답 실패"
                )

            result = data.get("result", {})

            for area in result.get("areas", []):

                for item in area.get("datas", []):

                    if item.get("cd") == code:

                        return (

                            item,

                            result.get(
                                "pollingInterval",
                                7000
                            )

                        )

            raise ValueError(
                f"종목 데이터 없음: {code}"
            )

        except (
            requests.RequestException,
            ValueError,
            TypeError
        ) as e:

            last_error = e

            if attempt < RETRIES:

                delay = min(
                    0.5 * (2 ** attempt) + random.uniform(0, 0.2),
                    5
                )

                time.sleep(delay)

    raise RuntimeError(str(last_error))


# ==========================================
# 주가 데이터 정규화
# ==========================================

def normalize_stock(item, polling_interval):

    code = normalize_code(
        item.get("cd")
    )

    price = safe_int(
        item.get("nv")
    )

    previous_close = safe_int(
        item.get("pcv")
    )

    if not code:
        raise ValueError("종목코드 없음")

    if price is None or previous_close is None:

        raise ValueError(
            f"가격 정보 없음: {code}"
        )

    if price <= 0 or previous_close <= 0:

        raise ValueError(
            f"잘못된 가격: {code}"
        )

    change = price - previous_close

    change_rate = (
        change / previous_close * 100
    )

    return {

        "code": code,

        "name": item.get("nm") or code,

        "price": price,

        "previous_close": previous_close,

        "change": change,

        "change_rate": round(
            change_rate,
            2
        ),

        "market_status": item.get("ms"),

        "accumulated_volume": safe_int(
            item.get("aq")
        ),

        "polling_interval": polling_interval,

        "fetched_at": now_korea()

    }


# ==========================================
# 종목별 수집
# ==========================================

def collect_one(code):

    try:

        item, polling_interval = request_stock(
            code
        )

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
# 병렬 작업
# ==========================================

def run_workers(codes, workers, success_data, failures):

    total = len(codes)

    completed = 0

    started = time.perf_counter()

    with ThreadPoolExecutor(
        max_workers=workers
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

            code = futures[future]

            try:

                result = future.result()

                if result["success"]:

                    success_data[code] = result["data"]

                    failures.pop(code, None)

                else:

                    failures[code] = result["error"]

            except Exception as e:

                failures[code] = str(e)

            if (

                completed % PROGRESS_INTERVAL == 0

                or completed == total

            ):

                elapsed = time.perf_counter() - started

                speed = (
                    completed / elapsed
                    if elapsed > 0 else 0
                )

                print(

                    f"[진행 {completed}/{total}] "

                    f"성공 {len(success_data)} "

                    f"실패 {len(failures)} "

                    f"속도 {speed:.1f}종목/초",

                    flush=True

                )


# ==========================================
# 전체 수집
# ==========================================

def collect_parallel(codes, workers):

    total = len(codes)

    started = time.perf_counter()

    previous_data = load_previous_data()

    success_data = {}

    failures = {}

    print("\n" + "=" * 55)
    print("네이버 실시간 주가 병렬 수집")
    print("=" * 55)

    print("전체 대상:", total)
    print("기존 데이터:", len(previous_data))
    print("동시 요청:", workers)

    # --------------------------------------
    # 1차 수집
    # --------------------------------------

    run_workers(
        codes,
        workers,
        success_data,
        failures
    )

    # --------------------------------------
    # 실패 종목만 재조회
    # --------------------------------------

    if failures:

        missing = list(failures.keys())

        print(
            f"\n실패 종목 재조회: {len(missing)}개",
            flush=True
        )

        retry_workers = max(
            1,
            workers // RETRY_WORKERS_DIVISOR
        )

        run_workers(
            missing,
            retry_workers,
            success_data,
            failures
        )

    # --------------------------------------
    # 결과 정렬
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

        for code, error in sorted(
            failures.items()
        )

    ]

    success_count = len(stocks)

    failure_count = len(failure_list)

    success_rate = (

        success_count / total * 100

        if total else 0

    )

    elapsed = round(
        time.perf_counter() - started,
        2
    )

    # --------------------------------------
    # 결과 백업
    # --------------------------------------

    if OUTPUT_FILE.exists():

        try:

            old_content = json.loads(
                OUTPUT_FILE.read_text(
                    encoding="utf-8"
                )
            )

            save_json(
                BACKUP_FILE,
                old_content
            )

        except Exception as e:

            print(
                f"[경고] 기존 파일 백업 실패: {e}"
            )

    # --------------------------------------
    # 최종 데이터 저장
    # --------------------------------------

    output = {

        "updated_at": now_korea(),

        "total": total,

        "success": success_count,

        "failed": failure_count,

        "success_rate": round(
            success_rate,
            2
        ),

        "elapsed_seconds": elapsed,

        "average_speed": round(
            total / elapsed,
            2
        ) if elapsed > 0 else 0,

        "stocks": stocks

    }

    save_json(
        OUTPUT_FILE,
        output
    )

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
        f"평균 속도: {total / elapsed:.1f}종목/초"
        if elapsed > 0 else "평균 속도: -"
    )

    print("결과 파일:", OUTPUT_FILE)
    print("실패 파일:", FAILURE_FILE)

    if BACKUP_FILE.exists():
        print("백업 파일:", BACKUP_FILE)

    return failure_count


# ==========================================
# 메인 실행
# ==========================================

def main():

    parser = argparse.ArgumentParser(

        description="네이버 실시간 주가 전체 종목 수집"

    )

    parser.add_argument(

        "--all",

        action="store_true",

        help="전체 종목 수집"

    )

    parser.add_argument(

        "--workers",

        type=int,

        default=MAX_WORKERS,

        help="동시 요청 수 (최대 8)"

    )

    args = parser.parse_args()

    workers = max(
        1,
        min(
            args.workers,
            MAX_ALLOWED_WORKERS
        )
    )

    if args.workers > MAX_ALLOWED_WORKERS:

        print(
            f"[안내] 동시 요청은 최대 {MAX_ALLOWED_WORKERS}개로 제한합니다."
        )

    print("\nranking.json 분석 중...")

    codes = extract_codes()

    print(
        f"ranking.json 종목코드 확보: {len(codes):,}개"
    )

    print(
        f"동시 요청 설정: {workers}"
    )

    failures = collect_parallel(
        codes,
        workers
    )

    if failures:

        print(
            f"\n[주의] 최종 수집 실패 종목: {failures}개"
        )


if __name__ == "__main__":

    main()
