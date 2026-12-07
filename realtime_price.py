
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

# 한 번에 조회할 종목 수
BATCH_SIZE = 30

# 배치 사이 대기 시간
REQUEST_INTERVAL = 0.3


# ==========================================
# 한국 시간
# ==========================================

def now_korea():
    return datetime.now(KST).isoformat(timespec="seconds")


# ==========================================
# 숫자 변환
# ==========================================

def to_int(value):

    if value is None:
        return None

    try:
        return int(str(value).replace(",", "").strip())
    except (ValueError, TypeError):
        return None


# ==========================================
# 종목 목록 읽기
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

        stocks[code] = str(row.get("name") or code)

    return stocks


# ==========================================
# 실시간 시세 데이터 정리
# ==========================================

def normalize_quote(item):

    code = normalize_code(item.get("cd"))

    price = to_int(item.get("nv"))

    previous_close = to_int(item.get("pcv"))

    if previous_close is None:
        previous_close = to_int(item.get("sv"))

    if price is None or previous_close is None:
        raise ValueError("가격 데이터 누락")

    if price <= 0 or previous_close <= 0:
        raise ValueError("잘못된 주가 데이터")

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
        "accumulated_volume": to_int(item.get("aq")),
        "fetched_at": now_korea()
    }


# ==========================================
# 여러 종목 일괄 조회
# ==========================================

def get_realtime_prices(codes):

    codes = [
        normalize_code(code)
        for code in codes
    ]

    if not codes:
        return {}

    # SERVICE_ITEM 조건을 하나의 요청으로 결합
    query = "|".join(
        f"SERVICE_ITEM:{code}"
        for code in codes
    )

    data = request_json(
        REALTIME_URL,
        params={"query": query},
        timeout=20,
        retries=2
    )

    if not isinstance(data, dict):
        raise ValueError("네이버 응답 형식 오류")

    if data.get("resultCode") != "success":
        raise RuntimeError("네이버 배치 조회 실패")

    result = data.get("result", {})
    quotes = {}

    for area in result.get("areas", []):

        for item in area.get("datas", []):

            code = str(item.get("cd", "")).upper()

            if code not in codes:
                continue

            try:
                quotes[code] = normalize_quote(item)

            except Exception as e:
                print(
                    f"[데이터 오류] {code}: {e}",
                    flush=True
                )

    return quotes


# ==========================================
# 단일 종목 조회 호환 함수
# ==========================================

def get_realtime_price(code):

    code = normalize_code(code)

    results = get_realtime_prices([code])

    if code not in results:
        raise ValueError(f"시세 데이터 없음: {code}")

    return results[code]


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
# 전체 종목 배치 수집
# ==========================================

def collect_all_realtime_prices():

    stocks = load_stock_codes()

    items = list(stocks.items())

    total = len(items)

    batches = [
        items[i:i + BATCH_SIZE]
        for i in range(0, total, BATCH_SIZE)
    ]

    results = {}
    failures = []

    start_time = time.monotonic()

    print("=" * 50)
    print("네이버 전체 종목 실시간 주가 배치 수집")
    print("=" * 50)

    print("대상 종목:", total)
    print("배치 크기:", BATCH_SIZE)
    print("전체 요청 예정:", len(batches))

    for batch_index, batch in enumerate(
        batches, start=1
    ):

        codes = [
            code for code, name in batch
        ]

        names = dict(batch)

        try:

            quotes = get_realtime_prices(codes)

            for code in codes:

                if code not in quotes:

                    failures.append({
                        "code": code,
                        "name": names[code],
                        "error": "API 응답에 종목 데이터 없음",
                        "failed_at": now_korea()
                    })

                    continue

                quotes[code]["name"] = names[code]
                results[code] = quotes[code]

            print(
                f"[배치 {batch_index}/{len(batches)}] "
                f"성공 {sum(code in quotes for code in codes)}/"
                f"{len(codes)} "
                f"| 누적 성공 {len(results)} "
                f"| 실패 {len(failures)}",
                flush=True
            )

        except Exception as e:

            for code in codes:

                failures.append({
                    "code": code,
                    "name": names[code],
                    "error": str(e),
                    "failed_at": now_korea()
                })

            print(
                f"[배치 실패 {batch_index}] {e}",
                flush=True
            )

        if batch_index < len(batches):
            time.sleep(REQUEST_INTERVAL)

    elapsed = round(
        time.monotonic() - start_time, 2
    )

    output = {
        "updated_at": now_korea(),
        "total": total,
        "success": len(results),
        "failed": len(failures),
        "elapsed_seconds": elapsed,
        "stocks": results
    }

    save_json(OUTPUT_FILE, output)

    save_json(
        FAILURE_FILE,
        {
            "updated_at": now_korea(),
            "total": len(failures),
            "failures": failures
        }
    )

    print()
    print("=" * 50)
    print("실시간 주가 수집 완료")
    print("=" * 50)

    print("전체:", total)
    print("성공:", len(results))
    print("실패:", len(failures))
    print("소요 시간:", elapsed, "초")
    print("결과 파일:", OUTPUT_FILE)
    print("실패 파일:", FAILURE_FILE)


# ==========================================
# 실행
# ==========================================

if __name__ == "__main__":

    collect_all_realtime_prices()
