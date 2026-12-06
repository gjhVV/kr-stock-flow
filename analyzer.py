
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

    """
    숫자 및 영문 혼합 6자리 종목코드 지원.

    예:
    005930
    000660
    0126Z0

    소문자는 대문자로 변환합니다.
    """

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
        )

        if value in ("", "-", "None", "null"):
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

        for value in obj.values():

            if isinstance(value, (dict, list)):

                yield from find_rows(value)


# =====================================
# 날짜 추출
# =====================================

def get_date(row):

    for key in DATE_FIELDS:

        value = row.get(key)

        if value:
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

    parsed_date = pd.to_datetime(
        str(value),
        errors="coerce"
    )

    if pd.isna(parsed_date):
        return None

    return parsed_date.strftime("%Y-%m-%d")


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

    """
    주말을 고려한 거래일 간격 검증.

    주의:
    한국거래소의 임시 휴장일 및 공휴일은
    별도 거래일 달력이 없으면 정확히 판별하지 못합니다.
    """

    if current_date <= previous_date:
        return False

    expected = previous_date + timedelta(days=1)

    while expected.weekday() >= 5:

        expected += timedelta(days=1)

    return current_date == expected


# =====================================
# 연속 순매수 일수 계산
# =====================================

def calculate_consecutive_days(group):

    group = group.sort_values(
        "date",
        ascending=False
    )

    if group.empty:
        return 0

    consecutive = 0
    previous_date = None

    for _, row in group.iterrows():

        current_date = row["date"]
        quantity = row["net_quantity"]

        if pd.isna(quantity) or quantity <= 0:
            break

        if previous_date is not None:

            if not is_next_trading_day(
                current_date,
                previous_date
            ):
                break

        consecutive += 1
        previous_date = current_date

    return consecutive


# =====================================
# 최근 연속 순매수 데이터 추출
# =====================================

def get_consecutive_records(group):

    group = group.sort_values(
        "date",
        ascending=False
    )

    records = []
    previous_date = None

    for _, row in group.iterrows():

        current_date = row["date"]
        quantity = row["net_quantity"]

        if pd.isna(quantity) or quantity <= 0:
            break

        if previous_date is not None:

            if not is_next_trading_day(
                current_date,
                previous_date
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
        df["date"],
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
            group
        )

        consecutive_days = len(consecutive)

        if consecutive_days < 3:
            continue

        recent = consecutive.head(3)

        market, investor, code, name = key

        latest = recent.iloc[0]

        is_new_entry = (
            consecutive_days == 3
        )

        results.append({

            "market": market,

            "investor": investor,

            "code": normalize_stock_code(code),

            "name": name,

            "days": int(consecutive_days),

            "is_new_entry": is_new_entry,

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
# 실행 완료
# =====================================

if __name__ == "__main__":

    print(
        "analyzer.py 모듈 준비 완료"
    )

    # 종목코드 검증 테스트
    test_codes = [
        "005930",
        "000660",
        "0126Z0",
        "0068Y0"
    ]

    for code in test_codes:

        print(
            f"{code} -> {normalize_stock_code(code)}"
        )
