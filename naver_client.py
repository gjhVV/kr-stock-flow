
import requests
import time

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
