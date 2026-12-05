
import json
import os
import sys
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

from naver_client import get_monthly_price_data


# ==========================================
# 파일 경로
# ==========================================

RANKING_FILE = "data/ranking.json"
PRICE_FILE = "data/prices.json"
FAILURE_FILE = "data/price_failures.json"

REQUEST_INTERVAL = 0.25
REQUEST_TIMEOUT = 15
REQUEST_RETRIES = 3


# ==========================================
# 한국 날짜
# ==========================================

def today_korea():
    return datetime.now(
        ZoneInfo("Asia/Seoul")
    ).date()


# ==========================================
# JSON 불러오기
# ==========================================

def load_json(path, default):

    if not os.path.exists(path):
        return default

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ==========================================
# JSON 안전 저장
# ==========================================

def save_json(path, data):

    directory = os.path.dirname(path)

    if directory:
        os.makedirs(directory, exist_ok=True)

    temp = path + ".tmp"

    try:
        with open(temp, "w", encoding="utf-8") as f:

            json.dump(
                data,
                f,
                ensure_ascii=False,
                indent=2
            )

            f.flush()
            os.fsync(f.fileno())

        os.replace(temp, path)

    finally:
        if os.path.exists(temp):
            os.remove(temp)


# ==========================================
# 종목 코드 정규화
# ==========================================

def normalize_code(code):

    return str(code or "").strip().zfill(6)


def stock_key(market, code):

    return (
        str(market).strip().upper(),
        normalize_code(code)
    )


def storage_key(market, code):

    return f"{str(market).strip().upper()}_{normalize_code(code)}"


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

        market = str(value.get("market", "")).strip()
        code = value.get("code")

        if code is None:

            if "_" in str(key):
                market, code = str(key).split("_", 1)

            else:
                code = key

        if not market or not str(code).strip():
            continue

        normalized_key = storage_key(
            market,
            code
        )

        result[normalized_key] = value

    return result


# ==========================================
# 주가 데이터 검증
# ==========================================

def validate_history(history):

    if not isinstance(history, list):
        raise ValueError(
            "주가 데이터가 리스트가 아닙니다."
        )

    normalized = {}

    for item in history:

        if not isinstance(item, dict):
            continue

        traded_date = item.get("date")
        close = item.get("close")

        if not traded_date or close is None:
            continue

        try:

            close = float(
                str(close).replace(",", "")
            )

        except (ValueError, TypeError):
            continue

        if close <= 0:
            continue

        date_string = str(traded_date)[:10]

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

    if len(result) < 2:
        raise ValueError(
            "유효한 주가 데이터가 2개 미만입니다."
        )

    return result


# ==========================================
# 랭킹 데이터에서 종목 추출
# ==========================================

def extract_unique_stocks(ranking):

    unique_stocks = {}

    for row in ranking:

        if not isinstance(row, dict):
            continue

        market = str(
            row.get("market", "")
        ).strip().upper()

        raw_code = str(
            row.get("code", "")
        ).strip()

        if not market or not raw_code:
            continue

        code = normalize_code(raw_code)

        if not code.isdigit() or code == "000000":
            continue

        key = stock_key(
            market,
            code
        )

        if key not in unique_stocks:

            unique_stocks[key] = {
                "market": market,
                "code": code,
                "name": row.get("name", code)
            }

    return unique_stocks


# ==========================================
# 메인
# ==========================================

def main():

    print("\n================================")
    print("       1개월 주가 수집 시작")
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
        f"기존 주가 데이터: {len(old_stocks)}개"
    )

    # 3. 고유 종목 추출

    unique_stocks = extract_unique_stocks(
        ranking
    )

    if not unique_stocks:

        raise RuntimeError(
            "수집할 종목이 없습니다."
        )

    print(f"랭킹 행: {len(ranking)}")
    print(f"고유 종목: {len(unique_stocks)}")

    # 4. 기존 데이터 보존

    result = dict(old_stocks)

    success = 0
    failures = 0
    preserved = 0

    failure_details = []

    # 5. 종목별 주가 수집

    for index, (key, stock) in enumerate(
        unique_stocks.items(),
        1
    ):

        market = stock["market"]
        code = stock["code"]
        name = stock["name"]

        save_key = storage_key(
            market,
            code
        )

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

            result[save_key] = {

                "market": market,

                "code": code,

                "name": name,

                "close": history[-1]["close"],

                "prices": history

            }

            success += 1

            print(
                f"[성공] {len(history)}일 주가 확보 "
                f"(최근 종가: {history[-1]['close']:,.0f}원)",
                flush=True
            )

        except Exception as e:

            failures += 1

            error_message = str(e)

            failure_details.append({

                "market": market,

                "code": code,

                "name": name,

                "error": error_message

            })

            # 기존 데이터가 있으면 보존

            if save_key in old_stocks:

                result[save_key] = old_stocks[
                    save_key
                ]

                preserved += 1

                print(
                    f"[보존] 기존 데이터 사용: {error_message}",
                    flush=True
                )

            else:

                print(
                    f"[실패] {error_message}",
                    flush=True
                )

        if index < len(unique_stocks):

            time.sleep(
                REQUEST_INTERVAL
            )

    # 6. 수집 결과

    print("\n================================")
    print("           수집 결과")
    print("================================")

    print(f"신규 수집 성공: {success}")
    print(f"수집 실패: {failures}")
    print(f"기존 데이터 보존: {preserved}")
    print(f"전체 저장 종목: {len(result)}")

    # 7. prices.json 저장
    # 모두 실패해도 파일 생성

    output = {

        "updated_at": today_korea().isoformat(),

        "stocks": result,

        "summary": {

            "requested": len(unique_stocks),

            "success": success,

            "failures": failures,

            "preserved": preserved

        }

    }

    save_json(
        PRICE_FILE,
        output
    )

    print(
        f"\n[저장 완료] {PRICE_FILE}",
        flush=True
    )

    # 8. 실패 내역 저장

    failure_output = {

        "updated_at": today_korea().isoformat(),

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

    # 9. ranking.json에 차트 연결

    linked = 0

    for row in ranking:

        if not isinstance(row, dict):
            continue

        key = storage_key(
            row.get("market", ""),
            row.get("code", "")
        )

        stock_data = result.get(
            key,
            {}
        )

        prices = stock_data.get(
            "prices",
            []
        )

        row["price_history"] = prices

        if isinstance(prices, list) and len(prices) >= 2:
            linked += 1

    save_json(
        RANKING_FILE,
        ranking
    )

    print(
        f"[저장 완료] {RANKING_FILE}"
    )

    # 10. 최종 검증

    saved = load_json(
        PRICE_FILE,
        {}
    )

    if not isinstance(saved, dict):
        raise RuntimeError(
            "prices.json 형식 오류"
        )

    if not isinstance(saved.get("stocks"), dict):
        raise RuntimeError(
            "prices.json stocks 데이터 오류"
        )

    saved_ranking = load_json(
        RANKING_FILE,
        []
    )

    if not isinstance(saved_ranking, list):
        raise RuntimeError(
            "ranking.json 저장 검증 실패"
        )

    print("\n================================")
    print("          작업 완료")
    print("================================")

    print(
        f"주가 저장 종목: {len(saved['stocks'])}"
    )

    print(
        f"차트 연결 행: {linked}/{len(ranking)}"
    )

    print(
        f"실패 종목: {len(failure_details)}"
    )

    print(
        "ranking.json price_history 연결 완료"
    )

    if success == 0:
        print(
            "\n[주의] 신규 주가 수집 성공 종목이 없습니다. "
            "price_failures.json을 확인하세요."
        )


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
