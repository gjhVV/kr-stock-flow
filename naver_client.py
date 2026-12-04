
import requests
import time

BASE = "https://api.stock.naver.com"

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://m.stock.naver.com/"
}

def get_investor_data(code):
    url = (
        f"{BASE}/api/stockSecurity/"
        f"investor-trend/v2/domestic/{code}"
    )

    params = {
        "exchangeType": "all",
        "size": 20,
        "cursor": ""
    }

    response = requests.get(
        url,
        params=params,
        headers=HEADERS,
        timeout=20
    )
    response.raise_for_status()
    time.sleep(0.15)

    return response.json()

