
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


def get_date(row):
    for key in DATE_FIELDS:
        value = row.get(key)

        if value:
            return str(value).strip()

    return None


def get_value(row, aliases):
    for key in aliases:
        if key in row:
            value = to_number(row[key])

            if value is not None:
                return value

    return None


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


def normalize_rows(payload, code, name, market):
    records = []

    if not isinstance(payload, (dict, list)):
        return records

    for row in find_rows(payload):

        date = normalize_date(get_date(row))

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

            quantity = get_value(row, aliases)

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


def calculate_consecutive_days(group):
    """
    가장 최근 거래일부터 거꾸로 확인하여
    연속 순매수 일수를 계산한다.

    순매수 수량이 0 이하이면 연속 횟수를 종료한다.
    """

    group = group.sort_values(
        "date",
        ascending=False
    )

    consecutive = 0
    previous_date = None

    for _, row in group.iterrows():

        current_date = row["date"]

        if row["net_quantity"] <= 0:
            break

        # 거래일 사이에 데이터가 빠진 경우
        # 연속 순매수로 간주하지 않음
        if previous_date is not None:

            gap = (previous_date - current_date).days

            # 주말과 공휴일은 허용하되
            # 7일 이상 날짜 간격은 중단
            if gap >= 7:
                break

        consecutive += 1
        previous_date = current_date

    return consecutive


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

    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce"
    )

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

    for key, group in df.groupby(keys):

        group = group.sort_values("date")

        # 실제 연속 순매수 일수 계산
        consecutive_days = calculate_consecutive_days(
            group
        )

        # 기존 기능 유지:
        # 최근 3거래일 모두 순매수인 종목만 추출
        if consecutive_days < 3:
            continue

        recent = group.tail(3)

        market, investor, code, name = key

        latest = recent.iloc[-1]

        results.append({
            "market": market,
            "investor": investor,
            "code": str(code).zfill(6),
            "name": name,

            # 실제 연속 순매수 일수
            "days": int(consecutive_days),

            # 신규 / 기존 판정
            "is_new_entry": consecutive_days <= 3,

            # 최근 거래일 주가
            "close": float(latest["close"]),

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

            "dates": [
                d.strftime("%Y-%m-%d")
                for d in recent["date"]
            ]
        })

    result = pd.DataFrame(results)

    if result.empty:
        return result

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

    return result.reset_index(drop=True)
