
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

REALTIME_URL = (
    "https://polling.finance.naver.com/api/realtime"
)

KST = ZoneInfo("Asia/Seoul")

BATCH_SIZE = 30
MAX_WORKERS = 3

REQUEST_TIMEOUT = 15
RETRIES = 1

_thread_local = threading.local()


# ==========================================
# 한국 시간
# ==========================================

def now_korea():

    return datetime.now(KST).isoformat(
        timespec="seconds"
    )


# ==========================================
# Session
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
# ranking.json 종목 코드 추출
# ==========================================

def extract_codes():

    if not RANKING_FILE.exists():

        raise FileNotFoundError(
            f"ranking.json 파일 없음: {RANKING_FILE}"
        )

    with open(
        RANKING_FILE,
        "r",
        encoding="utf-8"
    ) as f:

        data = json.load(f)

    if not isinstance(data, list):

        raise ValueError(
            "ranking.json 형식이 배열이 아닙니다."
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
            "ranking.json에서 종목 코드를 찾지 못했습니다."
        )

    return result


# ==========================================
# 다중 종목 API 요청
# ==========================================

def request_batch(codes):

    query = ",".join(
        f"SERVICE_ITEM:{code}"
        for code in codes
    )

    params = {
        "query": query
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

            stocks = {}

            for area in result.get("areas", []):

                for item in area.get("datas", []):

                    code = item.get("cd")

                    if code:
                        stocks[code] = item

            return (
                stocks,
                result.get("pollingInterval", 7000)
            )

        except Exception as e:

            last_error = e

            if attempt < RETRIES:

                time.sleep(
                    1 + attempt
                )

    raise RuntimeError(
        str(last_error)
    )


# ==========================================
# 데이터 변환
# ==========================================

def normalize_stock(item, polling_interval):

    code = normalize_code(
        item.get("cd")
    )

    price = item.get("nv")
    previous_close = item.get("pcv")

    if price is None or previous_close is None:

        raise ValueError(
            f"가격 데이터 없음: {code}"
        )

    price = int(price)
    previous_close = int(previous_close)

    if price <= 0 or previous_close <= 0:

        raise ValueError(
            f"잘못된 가격: {code}"
        )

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
# 단일 종목 재조회
# ==========================================

def collect_one(code):

    try:

        raw, polling_interval = request_batch(
            [code]
        )

        item = raw.get(code)

        if not item:

            raise ValueError(
                "종목 데이터 없음"
            )

        return normalize_stock(
            item,
            polling_interval
        )

    except Exception as e:

        return {
            "code": code,
            "error": str(e)
        }


# ==========================================
# 배치 수집
# ==========================================

def collect_batch(batch):

    try:

        raw, polling_interval = request_batch(
            batch
        )

        result = {}

        for code in batch:

            item = raw.get(code)

            if not item:
                continue

            try:

                result[code] = normalize_stock(
                    item,
                    polling_interval
                )

            except Exception:
                continue

        return batch, result, None

    except Exception as e:

        return batch, {}, str(e)


# ==========================================
# 전체 종목 수집
# ==========================================

def collect_all(codes):

    total = len(codes)

    success_data = {}
    failures = {}

    started = time.perf_counter()

    batches = [
        codes[i:i + BATCH_SIZE]
        for i in range(0, total, BATCH_SIZE)
    ]

    print("=" * 55)
    print("네이버 실시간 주가 배치 수집")
    print("=" * 55)

    print("전체 종목:", total)
    print("배치 크기:", BATCH_SIZE)
    print("전체 요청 예정:", len(batches))
    print("동시 요청:", MAX_WORKERS)

    # ======================================
    # 1차 다중 종목 조회
    # ======================================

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

        for index, future in enumerate(
            as_completed(futures),
            1
        ):

            batch, result, error = future.result()

            success_data.update(result)

            print(
                f"[배치 {index}/{len(batches)}] "
                f"성공 {len(result)}/{len(batch)} "
                f"| 누적 성공 {len(success_data)}",
                flush=True
            )

    # ======================================
    # 2차 누락 종목 재조회
    # ======================================

    missing = [
        code
        for code in codes
        if code not in success_data
    ]

    print(
        "\n누락 종목 개별 재조회:",
        len(missing),
        flush=True
    )

    completed = 0

    if missing:

        with ThreadPoolExecutor(
            max_workers=MAX_WORKERS
        ) as executor:

            futures = {
                executor.submit(
                    collect_one,
                    code
                ): code
                for code in missing
            }

            for future in as_completed(futures):

                completed += 1

                code = futures[future]

                try:

                    result = future.result()

                    if "error" not in result:

                        success_data[code] = result

                    else:

                        failures[code] = result["error"]

                except Exception as e:

                    failures[code] = str(e)

                if (
                    completed % 20 == 0
                    or completed == len(missing)
                ):

                    print(
                        f"[재조회 {completed}/{len(missing)}] "
                        f"성공 {len(success_data)} "
                        f"실패 {len(failures)}",
                        flush=True
                    )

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
        for code, error in sorted(
            failures.items()
        )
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

    save_json(
        OUTPUT_FILE,
        output
    )

    failure_output = {

        "updated_at": now_korea(),

        "total_failures": len(failure_list),

        "failures": failure_list
    }

    save_json(
        FAILURE_FILE,
        failure_output
    )

    # ======================================
    # 최종 결과
    # ======================================

    success_rate = (
        len(stocks) / total * 100
        if total else 0
    )

    print("\n" + "=" * 55)
    print("실시간 주가 수집 완료")
    print("=" * 55)

    print("전체:", total)
    print("성공:", len(stocks))
    print("실패:", len(failure_list))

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
        default=3,
        help="동시 요청 수 (최대 8)"
    )

    args = parser.parse_args()

    global MAX_WORKERS

    MAX_WORKERS = max(
        1,
        min(args.workers, 8)
    )

    print("\nranking.json 분석 중...")

    codes = extract_codes()

    print(
        f"ranking.json 종목코드 확보: {len(codes)}개"
    )

    print(
        f"동시 요청: {MAX_WORKERS}"
    )

    # --all 유무와 관계없이 기본은 전체 수집
    collect_all(codes)


if __name__ == "__main__":

    main()
