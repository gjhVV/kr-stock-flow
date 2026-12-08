
import re
import pandas as pd

from datetime import timedelta


# =====================================
# 투자자별 데이터 필드
# =====================================

INVESTOR_ALIASES = {
    "외국인": [
        "foreignerPureBuyQuant",
        "foreignerNetBuyQuantity",
        "foreignerNetBuy"
    ],
    "기관": [
        "organPureBuyQuant",
        "organizationNetBuyQuantity",
        "organNetBuy"
    ],
    "개인": [
        "individualPureBuyQuant",
        "individualNetBuyQuantity",
        "individualNetBuy"
    ],
    "금융투자": [
        "financeInvestmentNetBuy"
    ],
    "투신": [
        "trustNetBuy"
    ],
    "연기금": [
        "pensionNetBuy"
    ]
}


# =====================================
# 날짜 필드
# =====================================

DATE_FIELDS = [
    "localDate",
    "bizdate",
    "date",
    "tradeDate"
]


# =====================================
# 종목 코드 정규화
# =====================================

def normalize_stock_code(value):

    code = str(value or "").strip().upper()

    if not re.fullmatch(r"[0-9A-Z]{6}", code):
        raise ValueError(
            f"잘못된 종목 코드: {code}"
        )

    if code == "000000":
        raise ValueError(
            f"잘못된 종목 코드: {code}"
        )

    return code


# =====================================
# 숫자 변환
# =====================================

def to_number(value):

    if value is None:
        return None

    try:

        value = str(value).strip()

        value = (
            value
            .replace(",", "")
            .replace("+", "")
            .replace("%", "")
        )

        if value.lower() in (
            "",
            "-",
            "none",
            "null",
            "nan"
        ):
            return None

        number = float(value)

        if not pd.notna(number):
            return None

        return number

    except (ValueError, TypeError):

        return None


# =====================================
# JSON 내부 거래 데이터 탐색
# =====================================

def find_rows(obj):

    if isinstance(obj, list):

        for item in obj:

            if isinstance(item, dict):

                if any(
                    key in item
                    for key in DATE_FIELDS
                ):

                    yield item

                else:

                    yield from find_rows(item)

    elif isinstance(obj, dict):

        # dealTrendInfos를 포함한 모든 중첩 구조 탐색
        for value in obj.values():

            if isinstance(value, (dict, list)):

                yield from find_rows(value)


# =====================================
# 날짜 추출
# =====================================

def get_date(row):

    for key in DATE_FIELDS:

        value = row.get(key)

        if value is not None and str(value).strip():

            return str(value).strip()

    return None


# =====================================
# 투자자 순매수 값 추출
# =====================================

def get_value(row, aliases):

    for key in aliases:

        if key in row:

            value = to_number(row[key])

            if value is not None:
                return value

    return None


# =====================================
# 날짜 정규화
# =====================================

def normalize_date(value):

    if not value:
        return None

    value = str(value).strip()

    # 네이버 API YYYYMMDD 형식
    if re.fullmatch(r"\d{8}", value):

        parsed = pd.to_datetime(
            value,
            format="%Y%m%d",
            errors="coerce"
        )

    else:

        parsed = pd.to_datetime(
            value[:10],
            errors="coerce"
        )

    if pd.isna(parsed):
        return None

    return parsed.strftime("%Y-%m-%d")


# =====================================
# 원본 데이터 정규화
# =====================================

def normalize_rows(payload, code, name, market):

    records = []

    code = normalize_stock_code(code)

    if not isinstance(payload, (dict, list)):
        return records

    for row in find_rows(payload):

        date = normalize_date(
            get_date(row)
        )

        if not date:
            continue

        close = get_value(
            row,
            [
                "closePrice",
                "close",
                "closingPrice"
            ]
        )

        if close is None or close <= 0:
            continue

        change = get_value(
            row,
            [
                "compareToPreviousClosePrice",
                "changePrice",
                "compareToPreviousPriceValue"
            ]
        )

        if change is not None:

            previous_close = close - change

            if previous_close > 0:

                change_rate = (
                    change / previous_close
                ) * 100

            else:

                change_rate = None

        else:

            change_rate = None

        for investor, aliases in INVESTOR_ALIASES.items():

            quantity = get_value(
                row,
                aliases
            )

            if quantity is None:
                continue

            records.append({

                "date": date,

                "code": code,

                "name": str(name),

                "market": str(market).upper(),

                "investor": investor,

                "net_quantity": quantity,

                "close": close,

                "change": change,

                "change_rate": change_rate,

                "net_amount": quantity * close

            })

    return records


# =====================================
# 다음 거래일 검증
# =====================================

def is_next_trading_day(previous_date, current_date):

    if current_date <= previous_date:
        return False

    expected = previous_date + timedelta(days=1)

    while expected.weekday() >= 5:
        expected += timedelta(days=1)

    return current_date == expected


# =====================================
# 거래일 목록 기반 연속성 검증
# =====================================

def is_consecutive_session(
    previous_date,
    current_date,
    trading_calendar=None
):

    if current_date >= previous_date:
        return False

    if trading_calendar is None:

        return is_next_trading_day(
            current_date,
            previous_date
        )

    calendar = sorted(
        set(trading_calendar)
    )

    try:

        previous_index = calendar.index(
            previous_date
        )

        current_index = calendar.index(
            current_date
        )

        return (
            previous_index - current_index == 1
        )

    except ValueError:

        return False


# =====================================
# 연속 순매수 일수 계산
# =====================================

def calculate_consecutive_days(
    group,
    trading_calendar=None
):

    consecutive = get_consecutive_records(
        group,
        trading_calendar
    )

    return len(consecutive)


# =====================================
# 최근 연속 순매수 데이터 추출
# =====================================

def get_consecutive_records(
    group,
    trading_calendar=None
):

    group = group.sort_values(
        "date",
        ascending=False
    )

    if group.empty:
        return pd.DataFrame()

    records = []

    previous_date = None

    for _, row in group.iterrows():

        current_date = row["date"]

        quantity = row["net_quantity"]

        if pd.isna(quantity) or quantity <= 0:
            break

        if previous_date is not None:

            if not is_consecutive_session(
                previous_date,
                current_date,
                trading_calendar
            ):
                break

        records.append(row)

        previous_date = current_date

    return pd.DataFrame(records)


# =====================================
# 전체 투자자 분석
# =====================================

def analyze(records, previous=None):

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)

    required = [
        "date",
        "code",
        "name",
        "market",
        "investor",
        "net_quantity",
        "close",
        "net_amount"
    ]

    for column in required:

        if column not in df.columns:

            raise ValueError(
                f"필수 데이터 누락: {column}"
            )

    if "change" not in df.columns:
        df["change"] = None

    if "change_rate" not in df.columns:
        df["change_rate"] = None

    # =================================
    # 날짜 변환
    # =================================

    df["date"] = pd.to_datetime(
        df["date"].astype(str),
        errors="coerce"
    ).dt.normalize()

    # =================================
    # 숫자 변환
    # =================================

    numeric_columns = [
        "net_quantity",
        "close",
        "net_amount",
        "change",
        "change_rate"
    ]

    for column in numeric_columns:

        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    df = df.dropna(
        subset=[
            "date",
            "net_quantity",
            "close",
            "net_amount"
        ]
    )

    df = df[df["close"] > 0]

    # =================================
    # 종목 코드 정규화
    # =================================

    df["code"] = df["code"].apply(
        normalize_stock_code
    )

    df["market"] = (
        df["market"]
        .astype(str)
        .str.upper()
        .str.strip()
    )

    df["investor"] = (
        df["investor"]
        .astype(str)
        .str.strip()
    )

    df["name"] = (
        df["name"]
        .astype(str)
        .str.strip()
    )

    # =================================
    # 거래일 달력
    # =================================

    trading_calendar = sorted(
        df["date"].dropna().unique()
    )

    # =================================
    # 중복 거래일 제거
    # =================================

    df = (
        df.sort_values("date")
        .drop_duplicates(
            subset=[
                "market",
                "investor",
                "code",
                "date"
            ],
            keep="last"
        )
    )

    # =================================
    # 종목별 연속 순매수 분석
    # =================================

    results = []

    keys = [
        "market",
        "investor",
        "code",
        "name"
    ]

    for key, group in df.groupby(keys):

        group = group.sort_values(
            "date",
            ascending=True
        )

        consecutive = get_consecutive_records(
            group,
            trading_calendar
        )

        consecutive_days = len(consecutive)

        if consecutive_days < 3:
            continue

        # 최근 3거래일
        recent = consecutive.head(3)

        market, investor, code, name = key

        latest = recent.iloc[0]

        results.append({

            "market": market,

            "investor": investor,

            "code": normalize_stock_code(code),

            "name": name,

            "days": int(consecutive_days),

            "is_new_entry": (
                consecutive_days == 3
            ),

            "close": float(
                latest["close"]
            ),

            "change": (
                float(latest["change"])
                if pd.notna(latest["change"])
                else None
            ),

            "change_rate": (
                float(latest["change_rate"])
                if pd.notna(latest["change_rate"])
                else None
            ),

            "net_quantity": float(
                recent["net_quantity"].sum()
            ),

            "net_amount": float(
                recent["net_amount"].sum()
            ),

            "dates": [
                d.strftime("%Y-%m-%d")
                for d in sorted(recent["date"])
            ]

        })

    result = pd.DataFrame(results)

    if result.empty:
        return result

    # =================================
    # 투자자별 순매수 금액 순위
    # =================================

    result = result.sort_values(
        [
            "market",
            "investor",
            "net_amount"
        ],
        ascending=[
            True,
            True,
            False
        ]
    )

    result["rank"] = (
        result.groupby(
            [
                "market",
                "investor"
            ]
        )["net_amount"]
        .rank(
            method="first",
            ascending=False
        )
        .astype(int)
    )

    # =================================
    # 이전 순위 비교
    # =================================

    result["previous_rank"] = None

    if previous is not None:

        if isinstance(previous, pd.DataFrame):

            previous_df = previous.copy()

        elif isinstance(previous, list):

            previous_df = pd.DataFrame(previous)

        else:

            raise ValueError(
                "previous는 DataFrame 또는 list여야 합니다."
            )

        if not previous_df.empty:

            required_previous = [
                "market",
                "investor",
                "code",
                "rank"
            ]

            for column in required_previous:

                if column not in previous_df.columns:

                    raise ValueError(
                        f"이전 랭킹 데이터 누락: {column}"
                    )

            previous_df["code"] = (
                previous_df["code"].apply(
                    normalize_stock_code
                )
            )

            previous_df["market"] = (
                previous_df["market"]
                .astype(str)
                .str.upper()
                .str.strip()
            )

            previous_df["investor"] = (
                previous_df["investor"]
                .astype(str)
                .str.strip()
            )

            previous_df["rank"] = pd.to_numeric(
                previous_df["rank"],
                errors="coerce"
            )

            previous_map = {}

            for _, row in previous_df.iterrows():

                previous_key = (
                    row["market"],
                    row["investor"],
                    row["code"]
                )

                previous_map[previous_key] = (
                    int(row["rank"])
                    if pd.notna(row["rank"])
                    else None
                )

            result["previous_rank"] = result.apply(

                lambda row: previous_map.get(
                    (
                        row["market"],
                        row["investor"],
                        row["code"]
                    )
                ),

                axis=1

            )

    # =================================
    # 신규 / 기존 최종 판정
    # =================================

    result["is_new_entry"] = (
        result["days"] == 3
    )

    return result.reset_index(drop=True)


# =====================================
# 실행 완료 및 테스트
# =====================================

if __name__ == "__main__":

    print("=" * 50)
    print("analyzer.py 모듈 테스트")
    print("=" * 50)

    test_codes = [
        "005930",
        "000660",
        "0126Z0",
        "0068Y0"
    ]

    for code in test_codes:

        print(
            f"{code} -> "
            f"{normalize_stock_code(code)}"
        )

    # 날짜 테스트
    test_dates = [
        "20261208",
        "2026-12-08"
    ]

    for value in test_dates:

        print(
            f"{value} -> "
            f"{normalize_date(value)}"
        )

    # API 형식 테스트
    test_payload = {
        "dealTrendInfos": [
            {
                "bizdate": "20261208",
                "individualPureBuyQuant": "+1,119,988",
                "foreignerPureBuyQuant": "-1,102,295",
                "organPureBuyQuant": "-56,744",
                "closePrice": "186,200",
                "compareToPreviousClosePrice": "700"
            }
        ]
    }

    test_rows = normalize_rows(
        test_payload,
        "005930",
        "삼성전자",
        "KOSPI"
    )

    print("\n네이버 API 데이터 테스트")

    for row in test_rows:

        print(
            row["date"],
            row["investor"],
            row["net_quantity"]
        )

    assert len(test_rows) == 3

    assert all(
        row["date"] == "2026-12-08"
        for row in test_rows
    )

    print("\n모든 기본 테스트 성공")
