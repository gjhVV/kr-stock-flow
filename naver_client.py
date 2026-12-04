
import requests
import time

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://m.stock.naver.com/",
    "Accept": "application/json, text/plain, */*"
}

def get_investor_data(code, timeout=10):
    code = str(code).zfill(6)

    urls = [
        (
            "https://m.stock.naver.com/"
            "front-api/stock/domestic/trend",
            {"code": code}
        ),
        (
            "https://api.stock.naver.com/"
            f"api/domestic/detail/{code}/trend",
            {
                "tradeType": "KRX",
                "startIdx": 0,
                "pageSize": 20
            }
        )
    ]

    errors = []

    for url, params in urls:
        for attempt in range(2):
            try:
                response = requests.get(
                    url,
                    params=params,
                    headers=HEADERS,
                    timeout=(3, timeout)
                )

                if response.status_code == 404:
                    errors.append(f"404: {url}")
                    break

                response.raise_for_status()

                data = response.json()

                if not isinstance(data, (dict, list)):
                    raise ValueError("잘못된 JSON 구조")

                return data

            except requests.RequestException as e:
                errors.append(str(e))

                if attempt == 0:
                    time.sleep(1)

            except ValueError as e:
                errors.append(str(e))
                break

    raise RuntimeError(
        f"{code} 데이터 수집 실패: {' | '.join(errors)}"
    )
