
import json
import os
import sys
import time
import math

from datetime import datetime, date
from zoneinfo import ZoneInfo

from naver_client import get_monthly_price_data


# ==========================================
# 파일 경로
# ==========================================

RANKING_FILE = "data/ranking.json"
PRICE_FILE = "data/prices.json"
FAILURE_FILE = "data/price_failures.json"

# ==========================================
# API 설정
# ==========================================

REQUEST_INTERVAL = 0.35

REQUEST_TIMEOUT = 15
REQUEST_RETRIES = 3

MAX_HISTORY = 23


# ==========================================
# 한국 시간
# ==========================================

def now_korea():

    return datetime.now(
        ZoneInfo("Asia/Seoul")
    ).isoformat(timespec="seconds")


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

    code = str(code or "").strip().zfill(6)

    if not code.isdigit() or code == "000000":

        raise ValueError(
            f"잘못된 종목 코드: {code}"
        )

    return code


# ==========================================
# 저장 키
# ==========================================

def storage_key(market, code):

    market = str(market).strip().upper()

    if market not in ("KOSPI", "KOSDAQ"):
        raise ValueError(
            f"잘못된 시장: {market}"
        )

    return (
        f"{market}_{normalize_code(code)}"
    )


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

            market, code = str(key).split("_", 1)

        try:

            normalized_key = storage_key(
                market,
                code
            )

        except ValueError:
            continue

        prices = value.get("prices", [])

        try:

            prices = validate_history(
                prices,
                minimum=1
            )

        except ValueError:

            prices = []

        result[normalized_key] = {

            "market": market,

            "code": normalize_code(code),

            "name": str(
                value.get("name") or code
            ),

            "close": (
                prices[-1]["close"]
                if prices
                else safe_number(value.get("close"))
            ),

            "prices": prices[-MAX_HISTORY:]

        }

    return result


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

    print("\n================================")
    print("       1개월 주가 수집 시작")
    print("================================\n")

    os.makedirs("data", exist_ok=True)

    # 1. 랭킹 불러오기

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

    # 3. 수집 대상 추출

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

    # 4. 기존 데이터 보존

    result = dict(old_stocks)

    success = 0
    failures = 0
    preserved = 0

    failure_details = []

    # 5. 종목별 수집

    for index, (key, stock) in enumerate(
        unique_stocks.items(),
        1
    ):

        market = stock["market"]
        code = stock["code"]
        name = stock["name"]

        print(
            f"\n[{index}/{len(unique_stocks)}] "
            f"{name} ({market}, {code})",
            flush=True
        )

        try:

            history = get_monthly_price_data(
                code,
                timeout=REQUEST_TIMEOUT,
                retries=REQUEST_RETRIES
            )

            history = validate_history(
                history
            )

            # 기존 데이터와 신규 데이터 병합
            old_history = result.get(
                key,
                {}
            ).get("prices", [])

            merged = {}

            for item in old_history + history:

                merged[item["date"]] = item

            final_history = sorted(
                merged.values(),
                key=lambda x: x["date"]
            )[-MAX_HISTORY:]

            result[key] = {

                "market": market,

                "code": code,

                "name": name,

                "close": final_history[-1]["close"],

                "prices": final_history

            }

            success += 1

            print(
                f"[성공] {len(final_history)}일 확보 "
                f"| 종가 "
                f"{final_history[-1]['close']:,.0f}원",
                flush=True
            )

        except Exception as e:

            failures += 1

            failure_details.append({

                "market": market,

                "code": code,

                "name": name,

                "error": str(e)

            })

            if key in old_stocks:

                result[key] = old_stocks[key]

                preserved += 1

                print(
                    "[보존] 기존 주가 데이터 사용",
                    flush=True
                )

            else:

                print(
                    f"[실패] {e}",
                    flush=True
                )

        if index < len(unique_stocks):

            time.sleep(
                REQUEST_INTERVAL
            )

    # 6. 전체 결과

    print("\n================================")
    print("           수집 결과")
    print("================================")

    print(f"요청 종목: {len(unique_stocks)}")
    print(f"수집 성공: {success}")
    print(f"수집 실패: {failures}")
    print(f"기존 데이터 보존: {preserved}")
    print(f"전체 저장 종목: {len(result)}")

    # 7. prices.json 저장

    output = {

        "updated_at": now_korea(),

        "stocks": result,

        "summary": {

            "requested": len(unique_stocks),

            "success": success,

            "failures": failures,

            "preserved": preserved,

            "total_saved": len(result)

        }

    }

    save_json(
        PRICE_FILE,
        output
    )

    print(
        f"\n[저장 완료] {PRICE_FILE}"
    )

    # 8. 실패 내역 저장

    failure_output = {

        "updated_at": now_korea(),

        "total_failures": len(failure_details),

        "failures": failure_details

    }

    save_json(
        FAILURE_FILE,
        failure_output
    )

    print(
        f"[저장 완료] {FAILURE_FILE}"
    )

    # 9. ranking.json 연결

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

    # 10. 최종 검증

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
    print("          작업 완료")
    print("================================")

    print(
        f"주가 저장 종목: {len(saved_prices['stocks'])}"
    )

    print(
        f"차트 연결 행: {linked}/{len(ranking)}"
    )

    print(
        f"실패 종목: {len(failure_details)}"
    )

    if success == 0:

        print(
            "\n[주의] 신규 수집 성공 종목이 없습니다."
        )

        print(
            "price_failures.json을 확인하세요."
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
