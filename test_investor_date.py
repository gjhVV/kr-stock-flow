
from naver_client import get_investor_data
from analyzer import find_rows, get_date

TEST_CODES = {
    "005930": "삼성전자",
    "001000": "신라섬유",
}

TARGET_DATE = "20261208"


def normalize_date(value):
    """날짜 형식을 YYYYMMDD로 통일"""
    if not value:
        return None

    value = str(value).strip()

    digits = value[:10].replace("-", "").replace("/", "")

    if len(digits) != 8 or not digits.isdigit():
        return None

    return digits


def main():

    print("=" * 55)
    print("네이버 투자자 데이터 거래일 확인")
    print("=" * 55)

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

            date_map = {}

            for row in rows:

                raw_date = get_date(row)

                traded_date = normalize_date(raw_date)

                if traded_date:
                    date_map[traded_date] = raw_date

            dates = sorted(date_map.keys())

            print("API 데이터 행:", len(rows))
            print("거래일 수:", len(dates))

            for traded_date in dates:

                print(
                    "거래일:",
                    traded_date[:4] + "-" +
                    traded_date[4:6] + "-" +
                    traded_date[6:8]
                )

            if dates:

                latest = dates[-1]

                print("최신 거래일:", latest)

                if TARGET_DATE in date_map:

                    print("12월 8일 데이터: 확인")

                    matching_rows = [
                        row for row in rows
                        if normalize_date(get_date(row))
                        == TARGET_DATE
                    ]

                    print(
                        "12월 8일 원본 행:",
                        len(matching_rows)
                    )

                    for row in matching_rows:
                        print("원본 데이터:", row)

                else:

                    print("12월 8일 데이터: 없음")

            else:

                print("거래일 데이터가 없습니다.")

        except Exception as e:

            print("API 오류:", repr(e))

    print("\n" + "=" * 55)
    print("테스트 종료")
    print("=" * 55)


if __name__ == "__main__":
    main()
