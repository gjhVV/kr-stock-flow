
import requests
import time

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://m.stock.naver.com/",
    "Accept": "application/json, text/plain, */*"
}

def request_json(url, params=None):
    response = requests.get(
        url,
        params=params,
        headers=HEADERS,
        timeout=20
    )

    response.raise_for_status()
    return response.json()


def get_investor_data(code):
    code = str(code).zfill(6)

    # 1차: 모바일 증권 투자자 동향
    url = (
        "https://m.stock.naver.com/"
        "front-api/stock/domestic/trend"
    )

    try:
        result = request_json(
            url,
            {"code": code}
        )

        if result:
            return result

    except requests.RequestException as e:
        print(f"모바일 API 실패: {e}")

    time.sleep(0.3)

    # 2차: 종목 상세 투자자 동향
    url = (
        "https://api.stock.naver.com/"
        f"api/domestic/detail/{code}/trend"
    )

    result = request_json(
        url,
        {
            "tradeType": "KRX",
            "startIdx": 0,
            "pageSize": 20
        }
    )

    return result
