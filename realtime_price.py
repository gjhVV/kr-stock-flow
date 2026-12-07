
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from naver_client import (
    normalize_code,
    request_json
)


# ==========================================
# 네이버 실시간 시세 API
# ==========================================

REALTIME_URL = (
    "https://polling.finance.naver.com/api/realtime"
)

KST = ZoneInfo("Asia/Seoul")


# ==========================================
# 실시간 시세 조회
# ==========================================

def get_realtime_price(
    code,
    timeout=15,
    retries=2
):
    """
    네이버 증권 실시간 시세 조회

    기존 투자자 데이터에는 영향을 주지 않는다.
    """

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
        raise RuntimeError(
            f"네이버 시세 조회 실패: {code}"
        )

    result = data.get("result", {})
    areas = result.get("areas", [])

    stock_data = None

    for area in areas:
        for item in area.get("datas", []):
            if item.get("cd") == code:
                stock_data = item
                break

        if stock_data:
            break

    if not stock_data:
        raise ValueError(
            f"시세 데이터 없음: {code}"
        )

    # 현재가
    price = stock_data.get("nv")

    if price is None:
        raise ValueError("현재가 데이터 없음")

    price = int(price)

    # 전일 기준 가격
    previous_close = stock_data.get("pcv")

    if previous_close is None:
        previous_close = stock_data.get("sv")

    if previous_close is None:
        raise ValueError("전일 기준 가격 없음")

    previous_close = int(previous_close)

    if price <= 0 or previous_close <= 0:
        raise ValueError("잘못된 주가 데이터")

    # 전일 대비는 현재가와 전일 기준 가격으로 계산
    change = price - previous_close

    change_rate = (
        change / previous_close * 100
    )

    return {
        "code": code,
        "name": stock_data.get("nm", code),

        "price": price,
        "previous_close": previous_close,

        "change": change,
        "change_rate": round(change_rate, 2),

        "market_status": stock_data.get("ms"),

        "accumulated_volume": stock_data.get("aq"),

        "polling_interval": result.get(
            "pollingInterval", 7000
        ),

        "fetched_at": datetime.now(
            KST
        ).isoformat(timespec="seconds")
    }


# ==========================================
# 테스트
# ==========================================

if __name__ == "__main__":

    test_codes = [
        "005930"
    ]

    print("=" * 45)
    print("네이버 실시간 주가 API 테스트")
    print("=" * 45)

    for code in test_codes:

        try:

            result = get_realtime_price(code)

            print()
            print("종목:", result["name"])
            print("코드:", result["code"])

            print(
                "현재가:",
                f'{result["price"]:,}원'
            )

            print(
                "전일 기준 가격:",
                f'{result["previous_close"]:,}원'
            )

            print(
                "전일 대비:",
                f'{result["change"]:+,}원'
            )

            print(
                "등락률:",
                f'{result["change_rate"]:+.2f}%'
            )

            print(
                "장 상태:",
                result["market_status"]
            )

            print(
                "조회 시각:",
                result["fetched_at"]
            )

            print()
            print("API 테스트 성공")

        except Exception as e:

            print()
            print("API 테스트 실패:", e)

