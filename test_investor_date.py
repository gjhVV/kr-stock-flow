
from naver_client import get_investor_data

from analyzer import find_rows, get_date, DATE_FIELDS


TEST_CODES = {
    "005930": "삼성전자",
    "001000": "신라섬유",
}


for code, name in TEST_CODES.items():

    print("\n" + "=" * 50)
    print(name, code)
    print("=" * 50)

    try:
        payload = get_investor_data(
            code,
            timeout=20,
            retries=2
        )

        rows = list(find_rows(payload))

        dates = sorted({
            str(get_date(row))[:10]
            for row in rows
            if get_date(row)
        })

        print("API 내부 데이터 행:", len(rows))
        print("확인된 거래일:", len(dates))

        for traded_date in dates:
            print("-", traded_date)

        if dates:
            print("최신 데이터 날짜:", dates[-1])

    except Exception as e:
        print("오류:", e)

