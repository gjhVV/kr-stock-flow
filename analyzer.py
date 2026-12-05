
import pandas as pd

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
    "금융투자": ["financeInvestmentNetBuy"],
    "투신": ["trustNetBuy"],
    "연기금": ["pensionNetBuy"]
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
        value = value.replace(",", "").replace("+", "")

        if value in ("", "-", "None", "null"):
            return None

        return float(value)

    except (ValueError, TypeError):
        return None


# =====================================
# 데이터 행 탐색
# =====================================

def find_rows(obj):

    if isinstance(obj, list):

        for item in obj:

            if isinstance(item, dict):

                if any(key in item for key in DATE_FIELDS):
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
# 값 추출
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

def normalize_rows(payload, code, name, market):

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
            ["closePrice", "close", "closingPrice"]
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
# 연속 순매수 일수 계산
# =====================================

def calculate_consecutive_days(group):

    group = group.sort_values(
        "date",
        ascending=False
    )

    consecutive = 0

    # 실제 수집된 거래 데이터 행만 계산
    # 주말 및 공휴일 날짜 간격은 검사하지 않음

    for _, row in group.iterrows():

        # 순매수 중단 시 종료
        if row["net_quantity"] <= 0:
            break

        consecutive += 1

    return consecutive


# =====================================
# 투자자별 연속 순매수 분석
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

    # 날짜 변환
    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce"
    )

    # 숫자 변환
    for column in [
        "net_quantity",
        "close",
        "net_amount",
        "change",
        "change_rate"
    ]:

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

    # 종목 코드 정규화
    df["code"] = (
        df["code"]
        .astype(str)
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

    results = []

    keys = [
        "market",
        "investor",
        "code",
        "name"
    ]

    # =================================
    # 종목별 분석
    # =================================

    for key, group in df.groupby(keys):

        group = group.sort_values("date")

        consecutive_days = calculate_consecutive_days(
            group
        )

        # 3일 미만 제외
        if consecutive_days < 3:
            continue

        # 최근 3거래일 데이터
        recent = group.tail(3)

        market, investor, code, name = key

        latest = recent.iloc[-1]

        results.append({

            "market": market,

            "investor": investor,

            "code": str(code).zfill(6),

            "name": name,

            "days": int(consecutive_days),

            # 정확히 3일이면 신규
            # 4일 이상이면 기존
            "is_new_entry": consecutive_days == 3,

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
                for d in recent["date"]
            ]

        })

    result = pd.DataFrame(results)

    if result.empty:
        return result

    # =================================
    # 순매수 금액 순위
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
            ["market", "investor"]
        )["net_amount"]
        .rank(
            method="first",
            ascending=False
        )
        .astype(int)
    )

    # =================================
    # 이전 랭킹 비교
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
                previous_df["code"]
                .astype(str)
                .str.zfill(6)
            )

            previous_df["market"] = (
                previous_df["market"]
                .astype(str)
                .str.upper()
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

    return result.reset_index(drop=True)
