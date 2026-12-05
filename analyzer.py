
import pandas as pd


# =====================================
# 투자자 데이터 필드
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


DATE_FIELDS = [
    "localDate",
    "bizdate",
    "date",
    "tradeDate"
]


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
# JSON 내부 거래 데이터 검색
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
# 투자자 수량 추출
# =====================================

def get_value(row, aliases):

    for key in aliases:

        if key in row:

            value = to_number(
                row[key]
            )

            if value is not None:
                return value

    return None


# =====================================
# 날짜 정규화
# =====================================

def normalize_date(value):

    if not value:
        return None

    date = pd.to_datetime(
        str(value),
        errors="coerce"
    )

    if pd.isna(date):
        return None

    return date.strftime("%Y-%m-%d")


# =====================================
# 원본 데이터 정규화
# =====================================

def normalize_rows(
    payload,
    code,
    name,
    market
):

    records = []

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

                "code": str(code).zfill(6),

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
# 연속 순매수 계산
# =====================================

def calculate_consecutive_days(group):

    group = group.sort_values(
        "date",
        ascending=False
    )

    if group.empty:
        return 0

    # 실제 데이터에 존재하는 거래일 목록
    trading_dates = sorted(
        group["date"].dropna().unique(),
        reverse=True
    )

    if len(trading_dates) < 3:
        return 0

    consecutive = 0

    for traded_date in trading_dates:

        day_data = group[
            group["date"] == traded_date
        ]

        if day_data.empty:
            break

        quantity = day_data.iloc[-1][
            "net_quantity"
        ]

        # 순매수가 아니면 종료
        if pd.isna(quantity) or quantity <= 0:
            break

        consecutive += 1

    return consecutive


# =====================================
# 이전 랭킹 데이터 정규화
# =====================================

def normalize_previous(previous):

    if previous is None:
        return None

    if isinstance(previous, pd.DataFrame):

        previous_df = previous.copy()

    elif isinstance(previous, list):

        previous_df = pd.DataFrame(
            previous
        )

    else:

        raise ValueError(
            "previous는 DataFrame 또는 list여야 합니다."
        )

    if previous_df.empty:
        return previous_df

    required = [
        "market",
        "investor",
        "code",
        "rank"
    ]

    for column in required:

        if column not in previous_df.columns:

            raise ValueError(
                f"이전 랭킹 데이터 누락: {column}"
            )

    previous_df["market"] = (
        previous_df["market"]
        .astype(str)
        .str.upper()
    )

    previous_df["investor"] = (
        previous_df["investor"]
        .astype(str)
    )

    previous_df["code"] = (
        previous_df["code"]
        .astype(str)
        .str.replace(r"\.0$", "", regex=True)
        .str.zfill(6)
    )

    previous_df["rank"] = pd.to_numeric(
        previous_df["rank"],
        errors="coerce"
    )

    return previous_df


# =====================================
# 메인 분석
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

    # 선택 데이터
    for column in [
        "change",
        "change_rate"
    ]:

        if column not in df.columns:
            df[column] = None

    # 날짜 정규화
    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce"
    ).dt.normalize()

    # 숫자 정규화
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

    # 필수 데이터 결측 제거
    df = df.dropna(
        subset=[
            "date",
            "net_quantity",
            "close",
            "net_amount"
        ]
    )

    # 코드 정규화
    df["code"] = (
        df["code"]
        .astype(str)
        .str.replace(r"\.0$", "", regex=True)
        .str.zfill(6)
    )

    df["market"] = (
        df["market"]
        .astype(str)
        .str.upper()
    )

    df["investor"] = (
        df["investor"]
        .astype(str)
    )

    # 빈 데이터 제거
    df = df[
        (df["code"] != "000000")
        & (df["market"].isin(["KOSPI", "KOSDAQ"]))
    ]

    # 중복 제거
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

    if df.empty:
        return pd.DataFrame()

    results = []

    # 종목별 그룹
    keys = [
        "market",
        "investor",
        "code",
        "name"
    ]

    for key, group in df.groupby(
        keys,
        sort=False
    ):

        group = group.sort_values(
            "date"
        )

        # 연속 순매수 일수
        consecutive_days = calculate_consecutive_days(
            group
        )

        # 3일 미만 제외
        if consecutive_days < 3:
            continue

        # 가장 최근 3거래일
        recent = (
            group.sort_values("date")
            .tail(3)
        )

        if len(recent) < 3:
            continue

        market, investor, code, name = key

        latest = recent.iloc[-1]

        results.append({

            "market": market,

            "investor": investor,

            "code": str(code).zfill(6),

            "name": name,

            # 연속 순매수 일수
            "days": int(consecutive_days),

            # 정확히 3일이면 신규
            "is_new_entry": consecutive_days == 3,

            # 최근 종가
            "close": float(
                latest["close"]
            ),

            # 전일 대비 변동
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

            # 최근 3거래일 순매수 수량
            "net_quantity": float(
                recent["net_quantity"].sum()
            ),

            # 최근 3거래일 순매수 금액
            "net_amount": float(
                recent["net_amount"].sum()
            ),

            # 최근 3거래일
            "dates": [
                d.strftime("%Y-%m-%d")
                for d in recent["date"]
            ]

        })

    result = pd.DataFrame(
        results
    )

    if result.empty:
        return result

    # =====================================
    # 랭킹 계산
    # =====================================

    result = result.sort_values(
        [
            "market",
            "investor",
            "net_amount",
            "code"
        ],
        ascending=[
            True,
            True,
            False,
            True
        ]
    )

    result["rank"] = (
        result.groupby(
            ["market", "investor"]
        )["net_amount"]
        .rank(
            method="first",
            ascending=False
        )
        .astype(int)
    )

    # =====================================
    # 이전 순위 비교
    # =====================================

    result["previous_rank"] = None

    if previous is not None:

        previous_df = normalize_previous(
            previous
        )

        if not previous_df.empty:

            previous_map = {}

            for _, row in previous_df.iterrows():

                key = (
                    row["market"],
                    row["investor"],
                    row["code"]
                )

                old_rank = row["rank"]

                previous_map[key] = (
                    int(old_rank)
                    if pd.notna(old_rank)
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

    return result.reset_index(
        drop=True
    )
