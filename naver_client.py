
import requests
import time

BASE_URL = "네이버 기존 API 주소"

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://finance.naver.com/"
}


def get_investor_data(code, timeout=10, retries=2):
    session = requests.Session()
    session.headers.update(HEADERS)

    last_error = None

    try:
        for attempt in range(retries + 1):
            try:
                response = session.get(
                    BASE_URL,
                    params={"code": code},
                    timeout=(5, timeout)
                )

                response.raise_for_status()

                return response.json()

            except requests.RequestException as e:
                last_error = e

                if attempt < retries:
                    time.sleep(1.5 * (attempt + 1))

        raise RuntimeError(
            f"네이버 요청 실패: {code} - {last_error}"
        )

    finally:
        session.close()
