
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

def find_rows(obj):
    """API 응답에서 날짜별 투자자 행을 재귀적으로 찾습니다."""
    if isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict) and any(
                k in item for k in
                ["localDate", "bizdate", "date", "tradeDate"]
            ):
                yield item
            else:
                yield from find_rows(item)

    elif isinstance(obj, dict):
        for value in obj.values():
            if isinstance(value, (dict, list)):
                yield from find_rows(value)


def get_value(row, aliases):
    for key in aliases:
        if key in row and row[key] is not None:
            try:
                return float(
                    str(row[key]).replace(",", "")
                )
            except (ValueError, TypeError):
                pass
    return None


def normalize_rows(payload, code, name, market):
    records = []

    for row in find_rows(payload):
        date = (
            row.get("localDate")
            or row.get("bizdate")
            or row.get("date")
            or row.get("tradeDate")
        )

        if not date:
            continue

        close = get_value(row, [
            "closePrice", "close", "closingPrice"
        ])

        if close is None or close <= 0:
            continue

        for investor, aliases in INVESTOR_ALIASES.items():
            quantity = get_value(row, aliases)

            if quantity is None:
                continue

            records.append({
                "date": str(date),
                "code": str(code),
                "name": name,
                "market": market,
                "investor": investor,
                "net_quantity": quantity,
                "close": close,
                "net_amount": quantity * close
            })

    return records


def analyze(records):
    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)

    df["date"] = pd.to_datetime(
        df["date"].astype(str),
        format="%Y%m%d",
        errors="coerce"
    )

    df = df.dropna(subset=["date"])

    results = []

    keys = ["market", "investor", "code", "name"]

    for key, group in df.groupby(keys):
        group = (
            group.sort_values("date")
            .drop_duplicates("date", keep="last")
            .tail(3)
        )

        if len(group) != 3:
            continue

        # 실제 거래일 3개가 모두 순매수여야 통과
        if not (group["net_quantity"] > 0).all():
            continue

        market, investor, code, name = key

        results.append({
            "market": market,
            "investor": investor,
            "code": code,
            "name": name,
            "days": 3,
            "net_quantity": group["net_quantity"].sum(),
            "net_amount": group["net_amount"].sum(),
            "dates": [
                d.strftime("%Y-%m-%d")
                for d in group["date"]
            ]
        })

    result = pd.DataFrame(results)

    if result.empty:
        return result

    result = result.sort_values(
        ["market", "investor", "net_amount"],
        ascending=[True, True, False]
    )

    result["rank"] = (
        result.groupby(["market", "investor"])
        ["net_amount"].rank(
            method="first",
            ascending=False
        ).astype(int)
    )

    return result.reset_index(drop=True)

