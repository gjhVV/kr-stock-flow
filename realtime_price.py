
import requests
import json
from datetime import datetime
from zoneinfo import ZoneInfo

# ==========================================
# 네이버 실시간 시세 API
# ==========================================

REALTIME_URL = (
    "https://polling.finance.naver.com/api/realtime"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 "
        "Safari/537.36"
    ),
    "Referer": "https://m.stock.naver.com/"
}

KST = ZoneInfo("Asia/Seoul")


# ==========================================
# 다중 종목 조회 테스트
# ==========================================

def test_multiple_stocks():

    codes = [
        "005930",
        "000660",
        "035420"
    ]

    print("=" * 55)
    print("네이버 실시간 주가 다중 종목 API 테스트")
    print("=" * 55)

    print("대상 종목:", len(codes))
    print("종목 코드:", ", ".join(codes))

    # 다중 종목 조회 형식 테스트
    query = ",".join(
        f"SERVICE_ITEM:{code}"
        for code in codes
    )

    params = {
        "query": query
    }

    try:

        response = requests.get(
            REALTIME_URL,
            params=params,
            headers=HEADERS,
            timeout=20
        )

        print("\nHTTP 상태:", response.status_code)
        print("응답 URL:", response.url)

        response.raise_for_status()

        data = response.json()

        print("\n응답 JSON:")
        print(
            json.dumps(
                data,
                ensure_ascii=False,
                indent=2
            )[:15000]
        )

        if data.get("resultCode") != "success":
            print("\nAPI 응답 실패")
            return

        result = data.get("result", {})
        areas = result.get("areas", [])

        found = {}

        for area in areas:

            for item in area.get("datas", []):

                code = item.get("cd")

                if code in codes:

                    found[code] = item

        print("\n" + "=" * 55)
        print("종목별 조회 결과")
        print("=" * 55)

        for code in codes:

            item = found.get(code)

            if not item:

                print(f"[실패] {code}")
                continue

            price = item.get("nv")
            previous = item.get("pcv")

            change = None
            rate = None

            if price is not None and previous:

                change = int(price) - int(previous)

                rate = (
                    change / int(previous) * 100
                )

            print("\n종목:", item.get("nm"))
            print("코드:", code)
            print(
                "현재가:",
                f"{int(price):,}원" if price is not None else "-"
            )

            print(
                "전일 기준 가격:",
                f"{int(previous):,}원"
                if previous is not None else "-"
            )

            if change is not None:

                print(
                    "전일 대비:",
                    f"{change:+,}원"
                )

                print(
                    "등락률:",
                    f"{rate:+.2f}%"
                )

            print("장 상태:", item.get("ms"))

        print("\n" + "=" * 55)

        print(
            "조회 성공:",
            len(found),
            "/",
            len(codes)
        )

        print(
            "API pollingInterval:",
            result.get("pollingInterval")
        )

        print(
            "조회 시각:",
            datetime.now(KST).isoformat(
                timespec="seconds"
            )
        )

        if len(found) == len(codes):

            print("\n다중 종목 조회 성공")

        else:

            print("\n다중 종목 조회 일부 실패")

    except requests.RequestException as e:

        print("\nHTTP 요청 실패:", e)

    except ValueError as e:

        print("\nJSON 변환 실패:", e)

    except Exception as e:

        print("\n테스트 오류:", e)


# ==========================================
# 실행
# ==========================================

if __name__ == "__main__":

    test_multiple_stocks()
