
import argparse
import json
import time
import threading
import requests

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

from requests.adapters import HTTPAdapter

from naver_client import normalize_code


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

# 기본 동시 요청 수
MAX_WORKERS = 8

# 최대 동시 요청 제한
MAX_ALLOWED_WORKERS = 8

REQUEST_TIMEOUT = 12

# 최초 요청 재시도 횟수
RETRIES = 1

# 진행 상황 출력 간격
PROGRESS_INTERVAL = 25

_thread_local = threading.local()


# ==========================================
# 한국 시간
# ==========================================

def now_korea():

    return datetime.now(KST).isoformat(
        timespec="seconds"
    )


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
            indent=2
        )

    temp_path.replace(path)


# ==========================================
# 종목 코드 추출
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

                raw_code = value.get(key)

                if raw_code:

                    try:

                        codes.add(
                            normalize_code(raw_code)
                        )

                    except ValueError:
                        pass

            for child in value.values():

                if isinstance(child, (dict, list)):
                    scan(child)

    scan(data)

    result = sorted(codes)

    if not result:

        raise ValueError(
            "종목 코드를 찾지 못했습니다."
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
                timeout=(
                    5,
                    REQUEST_TIMEOUT
                )
            )

            # 요청 제한 및 서버 오류 처리
            if response.status_code == 429:

                if attempt < RETRIES:

                    time.sleep(
                        min(2 ** (attempt + 1), 5)
                    )

                    continue

                response.raise_for_status()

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

                time.sleep(
                    0.5 * (attempt + 1)
                )

    raise RuntimeError(
        str(last_error)
    )


# ==========================================
# 주가 데이터 변환
# ==========================================

def normalize_stock(item, polling_interval):

    code = normalize_code(
        item.get("cd")
    )

    price = item.get("nv")

    previous_close = item.get("pcv")

    if price is None or previous_close is None:

        raise ValueError(
            f"가격 정보 없음: {code}"
        )

    price = int(price)

    previous_close = int(previous_close)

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

        item, polling_interval = request_stock(
            code
        )

        result = normalize_stock(
            item,
            polling_interval
        )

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
# 병렬 수집
# ==========================================

def collect_parallel(codes, workers):

    total = len(codes)

    success_data = {}

    failures = {}

    completed = 0

    started = time.perf_counter()

    print("\n" + "=" * 55)
    print("네이버 실시간 주가 병렬 수집")
    print("=" * 55)

    print("대상 종목:", total)
    print("동시 요청:", workers)

    # --------------------------------------
    # 1차 병렬 조회
    # --------------------------------------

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

    # --------------------------------------
    # 2차 실패 종목 재조회
    # --------------------------------------

    missing = list(failures.keys())

    if missing:

        print(
            f"\n실패 종목 재조회: {len(missing)}개",
            flush=True
        )

        retry_failures = {}

        retry_completed = 0

        with ThreadPoolExecutor(
            max_workers=max(1, workers // 2)
        ) as executor:

            futures = {
                executor.submit(
                    collect_one,
                    code
                ): code

                for code in missing
            }

            for future in as_completed(futures):

                retry_completed += 1

                code = futures[future]

                try:

                    result = future.result()

                    if result["success"]:

                        success_data[code] = result["data"]

                    else:

                        retry_failures[code] = result["error"]

                except Exception as e:

                    retry_failures[code] = str(e)

                if (
                    retry_completed % PROGRESS_INTERVAL == 0
                    or retry_completed == len(missing)
                ):

                    print(
                        f"[재조회 {retry_completed}/{len(missing)}] "
                        f"성공 {len(success_data)} "
                        f"실패 {len(retry_failures)}",
                        flush=True
                    )

        failures = retry_failures

    elapsed = round(
        time.perf_counter() - started,
        2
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

    # --------------------------------------
    # 결과 저장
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

    print(
        "결과 파일:",
        OUTPUT_FILE
    )

    print(
        "실패 파일:",
        FAILURE_FILE
    )

    return failure_count


# ==========================================
# 실행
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
        default=8,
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

    print("\nranking.json 분석 중...")

    codes = extract_codes()

    print(
        f"ranking.json 종목코드 확보: {len(codes)}개"
    )

    print(
        f"동시 요청 설정: {workers}"
    )

    collect_parallel(
        codes,
        workers
    )


if __name__ == "__main__":

    main()
