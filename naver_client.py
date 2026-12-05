
import requests
import time
from datetime import date, timedelta

BASE_URL = "https://m.stock.naver.com/api/stock"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://m.stock.naver.com/"
}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)


def get_investor_data(code, timeout=10, retries=2):
    url = f"{BASE_URL}/{code}/integration"
    last_error = None

    for attempt in range(retries + 1):
        try:
            response = SESSION.get(
                url,
                timeout=(5, timeout)
            )
            response.raise_for_status()
            data = response.json()

            if not isinstance(data, dict):
                raise ValueError("잘못된 API 응답")

            if not isinstance(data.get("dealTrendInfos"), list):
                raise ValueError("dealTrendInfos 데이터가 없습니다.")

            return data

        except (requests.RequestException, ValueError) as e:
            last_error = e
            if attempt < retries:
                time.sleep(2 * (attempt + 1))

    raise RuntimeError(
        f"네이버 요청 실패: {code} - {last_error}"
    )


def get_monthly_price_data(code, timeout=10, retries=2):
    """
    최근 35일 이내 일별 종가 조회.
    반환값은 오래된 날짜부터 정렬된 리스트.
    """

    url = f"{BASE_URL}/{code}/price"
    params = {
        "pageSize": 60,
        "page": 1
    }

    last_error = None

    for attempt in range(retries + 1):
        try:
            response = SESSION.get(
                url,
                params=params,
                timeout=(5, timeout)
            )
            response.raise_for_status()

            data = response.json()

            if not isinstance(data, list):
                raise ValueError("주가 API 응답 형식 오류")

            today = date.today()
            start_date = today - timedelta(days=35)

            history = {}

            for item in data:
                if not isinstance(item, dict):
                    continue

                traded_at = item.get("localTradedAt")
                close_price = item.get("closePrice")

                if not traded_at or close_price is None:
                    continue

                try:
                    traded_date = date.fromisoformat(
                        str(traded_at)[:10]
                    )

                    close = float(
                        str(close_price).replace(",", "")
                    )

                except (ValueError, TypeError):
                    continue

                if not start_date <= traded_date <= today:
                    continue

                if close <= 0:
                    continue

                history[traded_date.isoformat()] = {
                    "date": traded_date.isoformat(),
                    "close": close
                }

            result = sorted(
                history.values(),
                key=lambda x: x["date"]
            )

            if len(result) < 2:
                raise ValueError("주가 데이터가 부족합니다.")

            return result

        except (requests.RequestException, ValueError) as e:
            last_error = e

            if attempt < retries:
                time.sleep(2 * (attempt + 1))

    raise RuntimeError(
        f"1개월 주가 조회 실패: {code} - {last_error}"
    )
