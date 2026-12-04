
import pandas as pd


# ==========================================
# 투자자별 네이버 API 필드
# ==========================================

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

CLOSE_FIELDS = [
    "closePrice",
    "close",
    "closingPrice"
]


# ==========================================
# 숫자 변환
# ==========================================

def to_number(value):

    if value is None:
        return None

    try:
        value = str(value).strip()
        value = value.replace(",", "")
        value = value.replace("+", "")

        if value in ("", "-", "None", "null"):
            return None

        return float(value)

    except (ValueError, TypeError):
        return None


# ==========================================
# API 응답에서 날짜별 데이터 찾기
# ==========================================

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


# ==========================================
# 날짜 필드 찾기
# ==========================================

def get_date(row):

    for key in DATE_FIELDS:

        value = row.get(key)

        if value:
            return str(value).strip()

    return None


# ==========================================
# 숫자 필드 찾기
# ==========================================

def get_value(row, aliases):

    for key in aliases:

        if key in row:

            value = to_number(row[key])

            if value is not None:
                return value

    return None


# ==========================================
# 날짜 형식 정규화
# ==========================================

def normalize_date(value):

    if value is None:
        return None

    try:

        date = pd.to_datetime(
            str(value),
            format="%Y%m%d",
            errors="coerce"
        )

        if pd.isna(date):

            date = pd.to_datetime(
                str(value),
                errors="coerce"
            )

        if pd.isna(date):
            return None

        return date.strftime("%Y-%m-%d")

    except Exception:

        return None


# ==========================================
# API 데이터 정규화
# ==========================================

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
            CLOSE_FIELDS
        )

        if close is None or close <= 0:
            continue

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

                "net_amount": quantity * close

            })

    return records


# ==========================================
# 이전 순위와 비교하여 신규 편입 판정
# ==========================================

def add_new_entry(current, previous):

    if current.empty:
        return current

    current = current.copy()

    if previous is None or previous.empty:

        current["previous_rank"] = None
        current["is_new_entry"] = None

        return current

    previous = previous.copy()

    previous["rank"] = pd.to_numeric(
        previous["rank"],
        errors="coerce"
    )

    previous_map = {}

    for _, row in previous.iterrows():

        key = (
            row["market"],
            row["investor"],
            str(row["code"]).zfill(6)
        )

        previous_map[key] = row["rank"]

    previous_ranks = []
    new_entries = []

    for _, row in current.iterrows():

        key = (
            row["market"],
            row["investor"],
            str(row["code"]).zfill(6)
        )

        old_rank = previous_map.get(key)

        if old_rank is None:

            previous_ranks.append(None)
            new_entries.append(True)

        else:

            previous_ranks.append(int(old_rank))
            new_entries.append(int(old_rank) > 20)

    current["previous_rank"] = previous_ranks
    current["is_new_entry"] = new_entries

    return current


# ==========================================
# 최근 3거래일 연속 순매수 분석
# ==========================================

def analyze(records, previous=None):

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)

    required_columns = [
        "date",
        "code",
        "name",
        "market",
        "investor",
        "net_quantity",
        "close",
        "net_amount"
    ]

    for column in required_columns:

        if column not in df.columns:
            raise ValueError(
                f"필수 데이터 컬럼 누락: {column}"
            )

    # 날짜 변환

    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce"
    )

    df = df.dropna(
        subset=["date"]
    )

    # 숫자 변환

    df["net_quantity"] = pd.to_numeric(
        df["net_quantity"],
        errors="coerce"
    )

    df["close"] = pd.to_numeric(
        df["close"],
        errors="coerce"
    )

    df["net_amount"] = pd.to_numeric(
        df["net_amount"],
        errors="coerce"
    )

    df = df.dropna(
        subset=[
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

    # 동일 날짜 중복 제거

    keys = [
        "market",
        "investor",
        "code",
        "date"
    ]

    df = (
        df.sort_values("date")
        .drop_duplicates(
            subset=keys,
            keep="last"
        )
    )

    results = []

    group_keys = [
        "market",
        "investor",
        "code",
        "name"
    ]

    for key, group in df.groupby(
        group_keys,
        sort=False
    ):

        group = group.sort_values(
            "date"
        )

        # 가장 최근 거래일 3개

        recent = group.tail(3)

        # 3개 거래일 데이터가 있어야 함

        if len(recent) != 3:
            continue

        # 3일 모두 순매수여야 함

        if not (
            recent["net_quantity"] > 0
        ).all():

            continue

        market, investor, code, name = key

        total_quantity = (
            recent["net_quantity"].sum()
        )

        total_amount = (
            recent["net_amount"].sum()
        )

        results.append({

            "market": market,

            "investor": investor,

            "code": str(code).zfill(6),

            "name": name,

            "days": 3,

            "net_quantity": float(
                total_quantity
            ),

            "net_amount": float(
                total_amount
            ),

            "dates": [
                date.strftime("%Y-%m-%d")
                for date in recent["date"]
            ]

        })

    result = pd.DataFrame(results)

    if result.empty:
        return result

    # 투자자별 순매수 금액 순위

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

    result = result.reset_index(
        drop=True
    )

    # 이전 랭킹과 비교

    if previous is not None:

        result = add_new_entry(
            result,
            previous
        )

    return result


# ==========================================
# 최신 TOP 20 추출
# ==========================================

def get_top20(result):

    if result.empty:
        return result

    return (
        result.sort_values(
            "net_amount",
            ascending=False
        )
        .groupby(
            ["market", "investor"],
            group_keys=False
        )
        .head(20)
        .reset_index(drop=True)
    )


# ==========================================
# 신규 편입 종목 추출
# ==========================================

def get_new_entries(result):

    if result.empty:
        return result

    if "is_new_entry" not in result.columns:
        return pd.DataFrame()

    return result[
        result["is_new_entry"] == True
    ].copy()


# ==========================================
# 기존 편입 종목 추출
# ==========================================

def get_existing_entries(result):

    if result.empty:
        return result

    if "is_new_entry" not in result.columns:
        return pd.DataFrame()

    return result[
        result["is_new_entry"] == False
    ].copy()
