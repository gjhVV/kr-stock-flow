
import time
import math
import re
import requests

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


# ==========================================
# 네이버 증권 API 설정
# ==========================================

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


# ==========================================
# 한국 날짜
# ==========================================

def today_korea():

    return datetime.now(
        ZoneInfo("Asia/Seoul")
    ).date()


# ==========================================
# 종목 코드 검증
# ==========================================

def normalize_code(code):

    """
    종목코드 정규화.

    허용:
    - 숫자 6자리
    - 영문 대문자 + 숫자 조합 6자리

    예:
    005930
    000660
    0126Z0
    0068Y0

    소문자는 대문자로 변환합니다.
    """

    code = str(code or "").strip().upper()

    if not re.fullmatch(r"[0-9A-Z]{6}", code):

        raise ValueError(
            f"잘못된 종목 코드: {code}"
        )

    if code == "000000":

        raise ValueError(
            f"잘못된 종목 코드: {code}"
        )

    return code


# ==========================================
# 숫자 변환
# ==========================================

def parse_number(value):

    if value is None:
        return None

    try:

        number = float(
            str(value).replace(",", "").strip()
        )

        if not math.isfinite(number):
            return None

        return number

    except (ValueError, TypeError):

        return None


# ==========================================
# 날짜 변환
# ==========================================

def parse_traded_date(value):

    if not value:
        return None

    try:

        return date.fromisoformat(
            str(value).strip()[:10]
        )

    except (ValueError, TypeError):

        return None


# ==========================================
# 공통 JSON API 요청
# ==========================================

def request_json(
    url,
    params=None,
    timeout=15,
    retries=3
):

    last_error = None

    retries = max(0, int(retries))

    for attempt in range(retries + 1):

        try:

            response = SESSION.get(
                url,
                params=params,
                timeout=(5, timeout)
            )

            response.raise_for_status()

            data = response.json()

            if data is None:

                raise ValueError(
                    "API 응답이 비어 있습니다."
                )

            return data

        except (
            requests.RequestException,
            ValueError
        ) as e:

            last_error = e

            print(
                f"[API 오류] "
                f"{attempt + 1}/{retries + 1}: {e}",
                flush=True
            )

            if attempt < retries:

                time.sleep(
                    min(2 ** (attempt + 1), 15)
                )

    raise RuntimeError(
        f"네이버 API 요청 실패: {last_error}"
    )


# ==========================================
# 투자자 순매수 데이터
# ==========================================

def get_investor_data(
    code,
    timeout=15,
    retries=3
):

    code = normalize_code(code)

    url = (
        f"{BASE_URL}/{code}/integration"
    )

    data = request_json(
        url,
        timeout=timeout,
        retries=retries
    )

    if not isinstance(data, dict):

        raise ValueError(
            f"투자자 응답 형식 오류: {code}"
        )

    if not isinstance(
        data.get("dealTrendInfos"),
        list
    ):

        raise ValueError(
            f"dealTrendInfos 데이터 없음: {code}"
        )

    return data


# ==========================================
# 최근 1개월 주가 데이터
# ==========================================

def get_monthly_price_data(
    code,
    timeout=15,
    retries=3
):

    """
    네이버 증권 일별 주가 조회.

    최근 45일 이내의 종가를 수집합니다.

    반환 형식:

    [
        {
            "date": "2026-11-02",
            "close": 100000.0
        }
    ]

    오래된 날짜부터 정렬합니다.
    """

    code = normalize_code(code)

    url = (
        f"{BASE_URL}/{code}/price"
    )

    params = {
        "pageSize": 60,
        "page": 1
    }

    data = request_json(
        url,
        params=params,
        timeout=timeout,
        retries=retries
    )

    if not isinstance(data, list):

        raise ValueError(
            f"주가 API 응답 형식 오류: {code}"
        )

    today = today_korea()

    start_date = (
        today - timedelta(days=45)
    )

    history = {}

    for item in data:

        if not isinstance(item, dict):
            continue

        traded_date = parse_traded_date(
            item.get("localTradedAt")
        )

        close = parse_number(
            item.get("closePrice")
        )

        if traded_date is None:
            continue

        if close is None or close <= 0:
            continue

        if not (
            start_date <= traded_date <= today
        ):
            continue

        date_string = traded_date.isoformat()

        history[date_string] = {

            "date": date_string,

            "close": close

        }

    result = sorted(
        history.values(),
        key=lambda x: x["date"]
    )

    if len(result) < 2:

        raise RuntimeError(
            f"주가 데이터 부족: "
            f"{code}, 확보 {len(result)}일"
        )

    return result


# ==========================================
# API 연결 테스트
# ==========================================

if __name__ == "__main__":

    test_codes = [
        "005930",
        "0126Z0"
    ]

    print("================================")
    print("네이버 증권 API 테스트")
    print("================================")

    for test_code in test_codes:

        print()
        print(f"[테스트] 종목코드: {test_code}")

        try:

            normalized = normalize_code(test_code)

            print(
                f"종목 코드 검증 성공: {normalized}"
            )

            data = get_monthly_price_data(
                normalized,
                timeout=15,
                retries=3
            )

            print(
                f"확보 거래일: {len(data)}일"
            )

            print(
                f"시작일: {data[0]['date']}"
            )

            print(
                f"마지막일: {data[-1]['date']}"
            )

            print(
                f"최근 종가: {data[-1]['close']:,.0f}원"
            )

            print("API 테스트 성공")

        except Exception as e:

            print(
                f"API 테스트 실패: {e}"
            )

