
import json
import time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from naver_client import normalize_code, request_json


# ==========================================
# 설정
# ==========================================

REALTIME_URL = (
    "https://polling.finance.naver.com/api/realtime"
)

KST = ZoneInfo("Asia/Seoul")

BASE_DIR = Path(__file__).resolve().parent

RANKING_FILE = BASE_DIR / "data" / "ranking.json"
OUTPUT_FILE = BASE_DIR / "data" / "realtime_prices.json"
FAILURE_FILE = BASE_DIR / "data" / "realtime_price_failures.json"

REQUEST_INTERVAL = 0.2


# ==========================================
# 한국 시간
# ==========================================

def now_korea():
    return datetime.now(KST).isoformat(timespec="seconds")


# ==========================================
# 종목코드 추출
# ==========================================

def load_stock_codes():

    if not RANKING_FILE.exists():
        raise FileNotFoundError(
            f"랭킹 파일 없음: {RANKING_FILE}"
        )

    with open(RANKING_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError("ranking.json 형식 오류")

    stocks = {}

    for row in data:

        if not isinstance(row, dict):
            continue

        try:
            code = normalize_code(row.get("code"))
        except ValueError:
            continue

        name = str(row.get("name") or code)

        stocks[code] = name

    return stocks


# ==========================================
# 네이버 실시간 시세 조회
# ==========================================

def get_realtime_price(code, timeout=15, retries=2):

    code = normalize_code(code)

    params = {
        "query": f"SERVICE_ITEM:{code}"
    }

    data = request_json(
        REALTIME_URL,
        params=params,
        timeout=timeout,
        retries=retries
    )

    if not isinstance(data, dict):
        raise ValueError("시세 응답 형식 오류")

    if data.get("resultCode") != "success":
        raise RuntimeError(f"시세 조회 실패: {code}")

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
        raise ValueError(f"시세 데이터 없음: {code}")

    price = stock_data.get("nv")

    previous_close = stock_data.get("pcv")

    if previous_close is None:
        previous_close = stock_data.get("sv")

    if price is None or previous_close is None:
        raise ValueError(f"가격 데이터 누락: {code}")

    price = int(price)
    previous_close = int(previous_close)

    if price <= 0 or previous_close <= 0:
        raise ValueError(f"잘못된 가격: {code}")

    change = price - previous_close

    change_rate = change / previous_close * 100

    return {
        "code": code,
        "name": stock_data.get("nm", code),
        "price": price,
        "previous_close": previous_close,
        "change": change,
        "change_rate": round(change_rate, 2),
        "market_status": stock_data.get("ms"),
        "accumulated_volume": stock_data.get("aq"),
        "fetched_at": now_korea()
    }


# ==========================================
# JSON 안전 저장
# ==========================================

def save_json(path, data):

    path.parent.mkdir(parents=True, exist_ok=True)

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
# 전체 종목 조회
# ==========================================

def collect_all_realtime_prices():

    stocks = load_stock_codes()

    print("=" * 50)
    print("네이버 전체 종목 실시간 주가 수집")
    print("=" * 50)

    print("대상 종목:", len(stocks))

    results = {}
    failures = []

    for index, (code, name) in enumerate(
        stocks.items(), start=1
    ):

        try:

            result = get_realtime_price(code)

            results[code] = result

            print(
                f"[성공 {index}/{len(stocks)}] "
                f"{name}({code}) "
                f"{result['price']:,}원 "
                f"{result['change_rate']:+.2f}%"
            )

        except Exception as e:

            failures.append({
                "code": code,
                "name": name,
                "error": str(e),
                "failed_at": now_korea()
            })

            print(
                f"[실패 {index}/{len(stocks)}] "
                f"{name}({code}): {e}"
            )

        if index < len(stocks):
            time.sleep(REQUEST_INTERVAL)

    output = {
        "updated_at": now_korea(),
        "total": len(stocks),
        "success": len(results),
        "failed": len(failures),
        "stocks": results
    }

    save_json(OUTPUT_FILE, output)

    save_json(
        FAILURE_FILE,
        {
            "updated_at": now_korea(),
            "failures": failures
        }
    )

    print()
    print("=" * 50)
    print("실시간 주가 수집 완료")
    print("=" * 50)

    print("전체:", len(stocks))
    print("성공:", len(results))
    print("실패:", len(failures))

    print("결과 파일:", OUTPUT_FILE)
    print("실패 파일:", FAILURE_FILE)


# ==========================================
# 실행
# ==========================================

if __name__ == "__main__":

    collect_all_realtime_prices()
