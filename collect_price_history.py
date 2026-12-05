
import json
import os
import sys
import time
from datetime import date

from naver_client import get_monthly_price_data


# ==========================================
# 파일 경로
# ==========================================

RANKING_FILE = "data/ranking.json"
PRICE_FILE = "data/prices.json"

# 종목당 요청 간격
REQUEST_INTERVAL = 0.25

# API 요청 설정
REQUEST_TIMEOUT = 15
REQUEST_RETRIES = 3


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

    return str(code).strip().zfill(6)


# ==========================================
# 종목 식별 키
# ==========================================

def stock_key(market, code):

    return (
        str(market).strip(),
        normalize_code(code)
    )


def storage_key(market, code):

    return f"{market}_{normalize_code(code)}"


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

        market = value.get("market", "")
        code = value.get("code")

        # 이전 형식은 key 자체가 종목 코드
        if code is None:
            if "_" in str(key):
                market, code = str(key).split("_", 1)
            else:
                code = key

        if not market:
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
        raise ValueError("주가 데이터가 리스트가 아닙니다.")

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

        normalized[str(traded_date)] = {
            "date": str(traded_date),
            "close": close
        }

    result = sorted(
        normalized.values(),
        key=lambda x: x["date"]
    )

    if len(result) < 2:
        raise ValueError("유효한 주가 데이터가 2개 미만입니다.")

    return result


# ==========================================
# 메인
# ==========================================

def main():

    print("\n================================")
    print("       1개월 주가 수집 시작")
    print("================================\n")

    os.makedirs("data", exist_ok=True)

    # --------------------------------------
    # 1. 랭킹 데이터 불러오기
    # --------------------------------------

    ranking = load_json(
        RANKING_FILE,
        []
    )

    if not isinstance(ranking, list) or not ranking:

        raise RuntimeError(
            "ranking.json이 없거나 데이터가 비어 있습니다."
        )

    # --------------------------------------
    # 2. 기존 주가 데이터 불러오기
    # --------------------------------------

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

    # --------------------------------------
    # 3. 고유 종목 추출
    # --------------------------------------

    unique_stocks = {}

    for row in ranking:

        if not isinstance(row, dict):
            continue

        code = normalize_code(
            row.get("code", "")
        )

        market = str(
            row.get("market", "")
        ).strip()

        if not market or not code.isdigit():
            continue

        key = stock_key(
            market,
            code
        )

        unique_stocks[key] = row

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

    # --------------------------------------
    # 4. 기존 데이터 복사
    # --------------------------------------

    result = dict(old_stocks)

    success = 0
    failures = 0
    preserved = 0

    # --------------------------------------
    # 5. 종목별 주가 수집
    # --------------------------------------

    for index, (key, stock) in enumerate(
        unique_stocks.items(),
        1
    ):

        market, code = key

        name = stock.get(
            "name",
            code
        )

        save_key = storage_key(
            market,
            code
        )

        print(
            f"\n[{index}/{len(unique_stocks)}] "
            f"{name} ({code})"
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
                f"[성공] {len(history)}일 주가 확보"
            )

        except Exception as e:

            failures += 1

            # 기존 데이터가 있다면 유지
            if save_key in old_stocks:

                result[save_key] = old_stocks[
                    save_key
                ]

                preserved += 1

                print(
                    f"[보존] 기존 차트 데이터 사용: {e}"
                )

            else:

                print(
                    f"[실패] {e}"
                )

        if index < len(unique_stocks):

            time.sleep(
                REQUEST_INTERVAL
            )

    # --------------------------------------
    # 6. 수집 결과 확인
    # --------------------------------------

    print("\n================================")
    print("           수집 결과")
    print("================================")

    print(f"신규 수집 성공: {success}")
    print(f"수집 실패: {failures}")
    print(f"기존 데이터 보존: {preserved}")
    print(f"전체 저장 종목: {len(result)}")

    # 신규 수집도 실패하고 기존 데이터도 없으면
    # 기존 파일을 덮어쓰지 않는다.
    if success == 0 and not old_stocks:

        raise RuntimeError(
            "주가 수집에 모두 실패했습니다. "
            "prices.json을 생성하지 않았습니다."
        )

    # --------------------------------------
    # 7. prices.json 저장
    # --------------------------------------

    output = {

        "updated_at": date.today().isoformat(),

        "stocks": result

    }

    save_json(
        PRICE_FILE,
        output
    )

    print(
        f"\n[저장 완료] {PRICE_FILE}"
    )

    # --------------------------------------
    # 8. ranking.json 차트 데이터 연결
    # --------------------------------------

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

    save_json(
        RANKING_FILE,
        ranking
    )

    print(
        f"[저장 완료] {RANKING_FILE}"
    )

    # --------------------------------------
    # 9. 최종 검증
    # --------------------------------------

    saved = load_json(
        PRICE_FILE,
        {}
    )

    if not isinstance(
        saved.get("stocks"),
        dict
    ):

        raise RuntimeError(
            "prices.json 저장 검증 실패"
        )

    print("\n================================")
    print("          작업 완료")
    print("================================")

    print(
        f"주가 데이터 종목: {len(saved['stocks'])}"
    )

    print(
        "ranking.json price_history 연결 완료"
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
