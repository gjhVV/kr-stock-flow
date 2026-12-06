
import json
import os
import sys
import time
import math
import re

from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed
)

from naver_client import get_monthly_price_data


# ==========================================
# 파일 경로
# ==========================================

RANKING_FILE = "data/ranking.json"
PRICE_FILE = "data/prices.json"
FAILURE_FILE = "data/price_failures.json"


# ==========================================
# 수집 설정
# ==========================================

MAX_WORKERS = 5

REQUEST_TIMEOUT = 15
REQUEST_RETRIES = 2

MAX_HISTORY = 23

CHECKPOINT_INTERVAL = 20

MIN_HISTORY = 2


# ==========================================
# 한국 시간
# ==========================================

def now_korea():

    return datetime.now(
        ZoneInfo("Asia/Seoul")
    )


def now_korea_string():

    return now_korea().isoformat(
        timespec="seconds"
    )


# ==========================================
# JSON 읽기
# ==========================================

def load_json(path, default):

    if not os.path.exists(path):
        return default

    try:

        with open(
            path,
            "r",
            encoding="utf-8"
        ) as f:

            return json.load(f)

    except (json.JSONDecodeError, OSError) as e:

        raise RuntimeError(
            f"JSON 읽기 오류: {path} - {e}"
        )


# ==========================================
# JSON 안전 저장
# ==========================================

def save_json(path, data):

    directory = os.path.dirname(path)

    if directory:
        os.makedirs(directory, exist_ok=True)

    temp = path + ".tmp"

    try:

        with open(
            temp,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                data,
                f,
                ensure_ascii=False,
                allow_nan=False,
                indent=2
            )

            f.flush()
            os.fsync(f.fileno())

        os.replace(temp, path)

    finally:

        if os.path.exists(temp):
            os.remove(temp)


# ==========================================
# 숫자 변환
# ==========================================

def safe_number(value):

    try:

        number = float(
            str(value).replace(",", "").strip()
        )

        if not math.isfinite(number):
            return None

        return number

    except (ValueError, TypeError):

        return None


# ==========================================
# 종목 코드 정규화
# ==========================================

def normalize_code(code):

    code = str(code or "").strip().upper()

    if not re.fullmatch(r"[0-9A-Z]{6}", code):

        raise ValueError(
            f"잘못된 종목 코드: {code}"
        )

    if code == "000000":

        raise ValueError(
            f"잘못된 종목 코드: {code}"
        )

    return code


# ==========================================
# 저장 키
# ==========================================

def storage_key(market, code):

    market = str(
        market
    ).strip().upper()

    if market not in ("KOSPI", "KOSDAQ"):

        raise ValueError(
            f"잘못된 시장: {market}"
        )

    return (
        f"{market}_{normalize_code(code)}"
    )


# ==========================================
# 주가 데이터 검증
# ==========================================

def validate_history(history, minimum=2):

    if not isinstance(history, list):

        raise ValueError(
            "주가 데이터 형식 오류"
        )

    normalized = {}

    for item in history:

        if not isinstance(item, dict):
            continue

        traded_date = item.get("date")

        close = safe_number(
            item.get("close")
        )

        if not traded_date or close is None:
            continue

        if close <= 0:
            continue

        date_string = str(
            traded_date
        )[:10]

        try:

            date.fromisoformat(date_string)

        except ValueError:
            continue

        normalized[date_string] = {

            "date": date_string,

            "close": close

        }

    result = sorted(
        normalized.values(),
        key=lambda x: x["date"]
    )

    if len(result) < minimum:

        raise ValueError(
            f"유효한 주가 데이터 부족: {len(result)}일"
        )

    return result[-MAX_HISTORY:]


# ==========================================
# 기존 주가 데이터 정규화
# ==========================================

def normalize_old_stocks(data):

    if not isinstance(data, dict):
        return {}

    stocks = data.get("stocks", {})

    if not isinstance(stocks, dict):
        return {}

    result = {}

    for key, value in stocks.items():

        if not isinstance(value, dict):
            continue

        market = str(
            value.get("market", "")
        ).upper()

        code = value.get("code")

        if code is None and "_" in str(key):

            market, code = str(key).split(
                "_", 1
            )

        try:

            normalized_code = normalize_code(code)

            normalized_key = storage_key(
                market,
                normalized_code
            )

        except ValueError:
            continue

        try:

            prices = validate_history(
                value.get("prices", []),
                minimum=1
            )

        except ValueError:

            prices = []

        result[normalized_key] = {

            "market": market,

            "code": normalized_code,

            "name": str(
                value.get("name") or normalized_code
            ),

            "close": (
                prices[-1]["close"]
                if prices
                else safe_number(value.get("close"))
            ),

            "prices": prices

        }

    return result


# ==========================================
# 최신 거래일 예상
# ==========================================

def expected_latest_weekday():

    today = now_korea().date()

    while today.weekday() >= 5:

        today -= timedelta(days=1)

    return today


# ==========================================
# 기존 데이터 최신 여부
# ==========================================

def is_cache_fresh(stock):

    prices = stock.get("prices", [])

    if len(prices) < MIN_HISTORY:
        return False

    try:

        latest_date = date.fromisoformat(
            prices[-1]["date"]
        )

    except (ValueError, KeyError, TypeError):
        return False

    expected_date = expected_latest_weekday()

    return latest_date >= expected_date


# ==========================================
# 랭킹 종목 추출
# ==========================================

def extract_unique_stocks(ranking):

    unique_stocks = {}

    for row in ranking:

        if not isinstance(row, dict):
            continue

        market = str(
            row.get("market", "")
        ).strip().upper()

        try:

            code = normalize_code(
                row.get("code")
            )

            key = storage_key(
                market,
                code
            )

        except ValueError:
            continue

        if key not in unique_stocks:

            unique_stocks[key] = {

                "market": market,

                "code": code,

                "name": str(
                    row.get("name") or code
                )

            }

    return unique_stocks


# ==========================================
# 기존 데이터와 신규 데이터 병합
# ==========================================

def merge_history(old_history, new_history):

    merged = {}

    for item in old_history + new_history:

        merged[item["date"]] = item

    result = sorted(
        merged.values(),
        key=lambda x: x["date"]
    )

    return result[-MAX_HISTORY:]


# ==========================================
# 개별 종목 수집
# ==========================================

def collect_one(stock):

    market = stock["market"]
    code = stock["code"]
    name = stock["name"]

    history = get_monthly_price_data(
        code,
        timeout=REQUEST_TIMEOUT,
        retries=REQUEST_RETRIES
    )

    history = validate_history(
        history,
        minimum=MIN_HISTORY
    )

    return {

        "market": market,

        "code": code,

        "name": name,

        "prices": history

    }


# ==========================================
# 실패 내역 저장
# ==========================================

def save_failures(failures):

    output = {

        "updated_at": now_korea_string(),

        "total_failures": len(failures),

        "failures": failures

    }

    save_json(
        FAILURE_FILE,
        output
    )


# ==========================================
# 주가 데이터 저장
# ==========================================

def save_prices(stocks, summary):

    output = {

        "updated_at": now_korea_string(),

        "stocks": stocks,

        "summary": summary

    }

    save_json(
        PRICE_FILE,
        output
    )


# ==========================================
# ranking.json 차트 연결
# ==========================================

def attach_price_history(ranking, stocks):

    linked = 0

    for row in ranking:

        if not isinstance(row, dict):
            continue

        try:

            key = storage_key(
                row.get("market"),
                row.get("code")
            )

        except ValueError:

            row["price_history"] = []
            continue

        stock = stocks.get(key, {})

        history = stock.get(
            "prices",
            []
        )

        row["price_history"] = history[-MAX_HISTORY:]

        if len(row["price_history"]) >= 2:
            linked += 1

    return linked


# ==========================================
# 메인 실행
# ==========================================

def main():

    started = time.monotonic()

    print("\n================================")
    print("      병렬 1개월 주가 수집 시작")
    print("================================\n")

    os.makedirs("data", exist_ok=True)

    # 1. 랭킹 데이터

    ranking = load_json(
        RANKING_FILE,
        []
    )

    if not isinstance(ranking, list) or not ranking:

        raise RuntimeError(
            "ranking.json이 없거나 비어 있습니다."
        )

    # 2. 기존 주가 데이터

    old_data = load_json(
        PRICE_FILE,
        {}
    )

    old_stocks = normalize_old_stocks(
        old_data
    )

    print(
        f"기존 저장 종목: {len(old_stocks)}개"
    )

    # 3. 수집 종목 추출

    unique_stocks = extract_unique_stocks(
        ranking
    )

    if not unique_stocks:

        raise RuntimeError(
            "수집할 종목이 없습니다."
        )

    print(
        f"랭킹 행: {len(ranking)}"
    )

    print(
        f"고유 종목: {len(unique_stocks)}"
    )

    # 4. 결과 초기화

    result = dict(old_stocks)

    failures = []

    success = 0
    preserved = 0
    skipped = 0

    pending = {}

    # 5. 최신 데이터 재사용 및 수집 대상 구분

    for key, stock in unique_stocks.items():

        old_stock = old_stocks.get(key)

        if old_stock and is_cache_fresh(old_stock):

            result[key] = old_stock

            skipped += 1

        else:

            pending[key] = stock

    print(
        f"최신 데이터 재사용: {skipped}개"
    )

    print(
        f"신규 수집 대상: {len(pending)}개"
    )

    print(
        f"동시 수집 작업: {MAX_WORKERS}개"
    )

    # 6. 병렬 수집

    completed = 0
    total = len(pending)

    if pending:

        with ThreadPoolExecutor(
            max_workers=MAX_WORKERS
        ) as executor:

            future_map = {

                executor.submit(
                    collect_one,
                    stock
                ): (key, stock)

                for key, stock in pending.items()

            }

            for future in as_completed(future_map):

                key, stock = future_map[future]

                completed += 1

                try:

                    new_stock = future.result()

                    old_history = result.get(
                        key,
                        {}
                    ).get("prices", [])

                    final_history = merge_history(
                        old_history,
                        new_stock["prices"]
                    )

                    result[key] = {

                        "market": stock["market"],

                        "code": stock["code"],

                        "name": stock["name"],

                        "close": final_history[-1]["close"],

                        "prices": final_history

                    }

                    success += 1

                    print(
                        f"[성공] {completed}/{total} "
                        f"{stock['name']} "
                        f"({stock['code']}) "
                        f"| {len(final_history)}일",
                        flush=True
                    )

                except Exception as e:

                    failures.append({

                        "market": stock["market"],

                        "code": stock["code"],

                        "name": stock["name"],

                        "error": str(e)

                    })

                    if key in old_stocks:

                        result[key] = old_stocks[key]

                        preserved += 1

                        print(
                            f"[보존] {stock['name']} "
                            f"({stock['code']}) "
                            f"| 기존 데이터 사용 "
                            f"| {e}",
                            flush=True
                        )

                    else:

                        print(
                            f"[실패] {stock['name']} "
                            f"({stock['code']}) "
                            f"| {e}",
                            flush=True
                        )

                # 7. 중간 저장

                if completed % CHECKPOINT_INTERVAL == 0:

                    save_prices(
                        result,
                        {
                            "requested": len(unique_stocks),
                            "success": success,
                            "failures": len(failures),
                            "preserved": preserved,
                            "skipped": skipped,
                            "total_saved": len(result)
                        }
                    )

                    save_failures(failures)

                    print(
                        f"[중간 저장] "
                        f"{completed}/{total} 완료",
                        flush=True
                    )

    # 8. 최종 결과

    elapsed = int(
        time.monotonic() - started
    )

    summary = {

        "requested": len(unique_stocks),

        "success": success,

        "failures": len(failures),

        "preserved": preserved,

        "skipped": skipped,

        "total_saved": len(result),

        "elapsed_seconds": elapsed

    }

    print("\n================================")
    print("           수집 결과")
    print("================================")

    print(f"전체 대상: {len(unique_stocks)}")
    print(f"신규 수집 성공: {success}")
    print(f"기존 데이터 재사용: {skipped}")
    print(f"수집 실패: {len(failures)}")
    print(f"기존 데이터 보존: {preserved}")
    print(f"전체 저장 종목: {len(result)}")
    print(f"소요 시간: {elapsed}초")

    # 9. 최종 저장

    save_prices(
        result,
        summary
    )

    print(
        f"\n[저장 완료] {PRICE_FILE}"
    )

    save_failures(failures)

    print(
        f"[저장 완료] {FAILURE_FILE}"
    )

    # 10. 랭킹 차트 연결

    linked = attach_price_history(
        ranking,
        result
    )

    save_json(
        RANKING_FILE,
        ranking
    )

    print(
        f"[저장 완료] {RANKING_FILE}"
    )

    # 11. 최종 검증

    saved_prices = load_json(
        PRICE_FILE,
        {}
    )

    saved_ranking = load_json(
        RANKING_FILE,
        []
    )

    if not isinstance(
        saved_prices.get("stocks"),
        dict
    ):

        raise RuntimeError(
            "prices.json 검증 실패"
        )

    if not isinstance(saved_ranking, list):

        raise RuntimeError(
            "ranking.json 검증 실패"
        )

    print("\n================================")
    print("           작업 완료")
    print("================================")

    print(
        f"주가 저장 종목: "
        f"{len(saved_prices['stocks'])}"
    )

    print(
        f"차트 연결 행: {linked}/{len(ranking)}"
    )

    print(
        f"실패 종목: {len(failures)}"
    )

    if success == 0 and skipped == 0:

        print(
            "\n[주의] 신규 수집 성공 종목이 없습니다."
        )

    print("\n주가 수집 작업 종료")


# ==========================================
# 실행
# ==========================================

if __name__ == "__main__":

    try:

        main()

    except Exception as e:

        print(
            f"\n[주가 수집 오류] {e}",
            flush=True
        )

        sys.exit(1)
