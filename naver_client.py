
import requests
import time
from datetime import date, datetime, timedelta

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
    """
    기존 투자자별 매매 동향 수집
    기존 기능 유지
    """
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

            if not isinstance(
                data.get("dealTrendInfos"), list
            ):
                raise ValueError(
                    "dealTrendInfos 데이터가 없습니다."
                )

            return data

        except (
            requests.RequestException,
            ValueError
        ) as e:
            last_error = e

            if attempt < retries:
                time.sleep(2 * (attempt + 1))

    raise RuntimeError(
        f"네이버 요청 실패: {code} - {last_error}"
    )


def get_monthly_price_data(code, timeout=10, retries=2):
    """
    최근 1개월 일별 주가 수집

    반환 예시:
    [
        {"date": "2026-11-05", "close": 25000},
        {"date": "2026-11-06", "close": 25800},
        {"date": "2026-11-09", "close": 25400}
    ]

    날짜는 오래된 순서부터 정렬
    """

    url = f"{BASE_URL}/{code}/price"

    params = {
        "pageSize": 40,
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
                raise ValueError(
                    "일별 주가 응답 형식이 올바르지 않습니다."
                )

            history = []

            # 최근 1개월 범위
            today = date.today()
            month_ago = today - timedelta(days=35)

            for item in data:
                if not isinstance(item, dict):
                    continue

                traded_at = item.get("localTradedAt")

                close_price = item.get("closePrice")

                if not traded_at or close_price is None:
                    continue

                try:
                    traded_date = datetime.strptime(
                        str(traded_at)[:10],
                        "%Y-%m-%d"
                    ).date()

                    close = float(
                        str(close_price).replace(",", "")
                    )

                except (ValueError, TypeError):
                    continue

                if close <= 0:
                    continue

                if traded_date < month_ago:
                    continue

                if traded_date > today:
                    continue

                history.append({
                    "date": traded_date.isoformat(),
                    "close": close
                })

            # 날짜 중복 제거
            unique_history = {
                item["date"]: item
                for item in history
            }

            # 오래된 날짜부터 정렬
            result = sorted(
                unique_history.values(),
                key=lambda x: x["date"]
            )

            if not result:
                raise ValueError(
                    f"{code} 최근 1개월 주가 데이터가 없습니다."
                )

            return result

        except (
            requests.RequestException,
            ValueError
        ) as e:
            last_error = e

            if attempt < retries:
                time.sleep(2 * (attempt + 1))

    raise RuntimeError(
        f"네이버 주가 요청 실패: {code} - {last_error}"
    )
