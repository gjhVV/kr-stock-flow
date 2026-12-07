
import requests
import json
from datetime import datetime
from zoneinfo import ZoneInfo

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


def test_multiple_stocks():

    codes = [
        "005930",
        "000660",
        "035420"
    ]

    print("=" * 55)
    print("네이버 실시간 주가 다중 종목 테스트")
    print("=" * 55)

    # 핵심 수정: 쉼표 대신 | 사용
    query = "|".join(
        f"SERVICE_ITEM:{code}"
        for code in codes
    )

    try:

        response = requests.get(
            REALTIME_URL,
            params={"query": query},
            headers=HEADERS,
            timeout=20
        )

        print("HTTP 상태:", response.status_code)

        response.raise_for_status()

        data = response.json()

        print("\nAPI 응답:")
        print(
            json.dumps(
                data,
                ensure_ascii=False,
                indent=2
            )[:12000]
        )

        if data.get("resultCode") != "success":
            raise RuntimeError("API 응답 실패")

        found = {}

        for area in data.get("result", {}).get("areas", []):

            for item in area.get("datas", []):

                code = item.get("cd")

                if code in codes:
                    found[code] = item

        print("\n종목별 결과")
        print("-" * 55)

        for code in codes:

            item = found.get(code)

            if not item:
                print(f"[실패] {code}")
                continue

            price = item.get("nv")
            previous = item.get("pcv")

            if price is None or previous is None:
                print(f"[가격 데이터 없음] {code}")
                continue

            change = int(price) - int(previous)
            rate = change / int(previous) * 100

            print(
                f'{item.get("nm")} ({code})'
            )

            print(f"현재가: {int(price):,}원")
            print(f"전일 대비: {change:+,}원")
            print(f"등락률: {rate:+.2f}%")
            print(f"장 상태: {item.get('ms')}")
            print("-" * 55)

        print(
            f"\n조회 성공: {len(found)}/{len(codes)}"
        )

        print(
            "조회 시각:",
            datetime.now(KST).isoformat(
                timespec="seconds"
            )
        )

        print(
            "권장 폴링 간격:",
            data.get("result", {}).get(
                "pollingInterval"
            ),
            "ms"
        )

    except Exception as e:

        print("테스트 실패:", str(e))


if __name__ == "__main__":
    test_multiple_stocks()
