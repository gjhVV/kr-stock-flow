
from naver_client import get_investor_data
from analyzer import find_rows, get_date

TEST_CODES = {
    "005930": "삼성전자",
    "001000": "신라섬유",
}

for code, name in TEST_CODES.items():

    print("\n" + "=" * 55)
    print(f"종목: {name} ({code})")
    print("=" * 55)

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

        print("API 데이터 행:", len(rows))
        print("거래일 수:", len(dates))

        for traded_date in dates:
            print("거래일:", traded_date)

        if dates:
            print("최신 거래일:", dates[-1])

            if "2026-12-08" in dates:
                print("12월 8일 데이터: 확인")
            else:
                print("12월 8일 데이터: 없음")

    except Exception as e:
        print("API 오류:", repr(e))

print("\n테스트 종료")
