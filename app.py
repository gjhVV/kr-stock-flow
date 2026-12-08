
import streamlit as st
import pandas as pd
import plotly.express as px
import json
import os
import math

from datetime import datetime
from zoneinfo import ZoneInfo


# =====================================
# 페이지 설정
# =====================================

st.set_page_config(
    page_title="국내 투자자 순매수 랭킹",
    page_icon="📈",
    layout="wide"
)

st.title("📈 투자자별 연속 순매수 랭킹")
st.caption("네이버 증권 데이터 기반 · KOSPI / KOSDAQ")


# =====================================
# 파일 경로
# =====================================

RANKING_FILE = "data/ranking.json"
PRICE_FILE = "data/prices.json"


# =====================================
# JSON 읽기
# =====================================

@st.cache_data(ttl=60)
def load_json(path):

    if not os.path.exists(path):
        return None

    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# =====================================
# 숫자 변환
# =====================================

def number(value, default=0):

    try:
        result = float(value)

        if not math.isfinite(result):
            return default

        return result

    except (ValueError, TypeError):
        return default


# =====================================
# 숫자 포맷
# =====================================

def format_money(value):

    value = number(value)

    return f"{value / 100_000_000:,.2f}억원"


def format_quantity(value):

    return f"{number(value):,.0f}"


def format_price(value):

    if pd.isna(value):
        return "-"

    return f"{number(value):,.0f}원"


# =====================================
# 새로고침
# =====================================

if st.button("🔄 데이터 새로고침"):

    st.cache_data.clear()
    st.rerun()


# =====================================
# 랭킹 데이터 불러오기
# =====================================

try:
    data = load_json(RANKING_FILE)

except Exception as e:

    st.error(f"랭킹 데이터 읽기 실패: {e}")
    st.stop()


if not isinstance(data, list) or not data:

    st.warning("아직 수집된 랭킹 데이터가 없습니다.")
    st.stop()


df = pd.DataFrame(data)


# =====================================
# 필수 컬럼 확인
# =====================================

required_columns = [
    "market",
    "investor",
    "code",
    "name",
    "days",
    "close",
    "net_quantity",
    "net_amount",
    "rank",
    "dates"
]

missing = [
    col for col in required_columns
    if col not in df.columns
]

if missing:

    st.error(f"필수 데이터 누락: {missing}")
    st.stop()


# =====================================
# 데이터 정리
# =====================================

df["code"] = (
    df["code"]
    .astype(str)
    .str.strip()
    .str.upper()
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

numeric_columns = [
    "days",
    "close",
    "net_quantity",
    "net_amount",
    "rank",
    "previous_rank",
    "change",
    "change_rate"
]

for col in numeric_columns:

    if col not in df.columns:
        df[col] = None

    df[col] = pd.to_numeric(
        df[col],
        errors="coerce"
    )

df["days"] = df["days"].fillna(0).astype(int)

df["rank"] = df["rank"].fillna(0).astype(int)


# =====================================
# 유효 데이터 필터
# =====================================

df = df[
    df["market"].isin(["KOSPI", "KOSDAQ"])
    & (df["days"] >= 3)
    & (df["rank"] > 0)
    & (df["net_amount"].notna())
].copy()

if df.empty:

    st.warning("유효한 랭킹 데이터가 없습니다.")
    st.stop()


# =====================================
# 신규 / 기존 판정
# =====================================

df["is_new_entry"] = (
    df["days"] == 3
)

df["entry_type"] = df["days"].apply(
    lambda x: "신규" if x == 3 else "기존"
)


# =====================================
# 순위 변화
# =====================================

def rank_change(row):

    old = row["previous_rank"]
    current = row["rank"]

    if pd.isna(old):
        return "NEW"

    difference = int(old) - int(current)

    if difference > 0:
        return f"▲ {difference}"

    if difference < 0:
        return f"▼ {abs(difference)}"

    return "-"


df["rank_change"] = df.apply(
    rank_change,
    axis=1
)


# =====================================
# 데이터 기준일
# =====================================

latest_date = None

for dates in df["dates"]:

    if isinstance(dates, list) and dates:

        current = max(map(str, dates))

        if latest_date is None or current > latest_date:
            latest_date = current


if latest_date:

    st.caption(f"📅 최근 분석 거래일: {latest_date}")


if os.path.exists(RANKING_FILE):

    modified = datetime.fromtimestamp(
        os.path.getmtime(RANKING_FILE),
        tz=ZoneInfo("Asia/Seoul")
    )

    st.caption(
        "마지막 파일 업데이트: "
        + modified.strftime("%Y-%m-%d %H:%M:%S")
    )


# =====================================
# 필터 영역
# =====================================

st.divider()
st.subheader("🔍 검색 조건")

c1, c2, c3 = st.columns(3)

with c1:

    market = st.selectbox(
        "시장",
        ["전체", "KOSPI", "KOSDAQ"]
    )

with c2:

    investor_order = [
        "외국인",
        "기관",
        "개인",
        "금융투자",
        "투신",
        "연기금"
    ]

    available = [
        x for x in investor_order
        if x in df["investor"].unique()
    ]

    investor = st.selectbox(
        "투자자",
        available
    )

with c3:

    entry_filter = st.selectbox(
        "편입 구분",
        ["전체", "신규", "기존"]
    )


search = st.text_input(
    "종목 검색",
    placeholder="종목명 또는 종목코드"
)


# =====================================
# 필터 적용
# =====================================

filtered = df.copy()

if market != "전체":

    filtered = filtered[
        filtered["market"] == market
    ]

filtered = filtered[
    filtered["investor"] == investor
]

if entry_filter == "신규":

    filtered = filtered[
        filtered["days"] == 3
    ]

elif entry_filter == "기존":

    filtered = filtered[
        filtered["days"] >= 4
    ]


if search.strip():

    keyword = search.strip()

    filtered = filtered[
        filtered["name"].str.contains(
            keyword,
            case=False,
            na=False
        )
        |
        filtered["code"].str.contains(
            keyword,
            case=False,
            na=False
        )
    ]


filtered = filtered.sort_values(
    "net_amount",
    ascending=False
).reset_index(drop=True)


# =====================================
# 요약 지표
# =====================================

st.divider()
st.subheader("📊 시장 요약")

total = len(filtered)

new_count = int(
    (filtered["days"] == 3).sum()
)

existing_count = int(
    (filtered["days"] >= 4).sum()
)

total_amount = filtered["net_amount"].sum()

c1, c2, c3, c4 = st.columns(4)

c1.metric(
    "검색 종목",
    f"{total:,}개"
)

c2.metric(
    "신규 편입",
    f"{new_count:,}개"
)

c3.metric(
    "기존 편입",
    f"{existing_count:,}개"
)

c4.metric(
    "누적 순매수 금액",
    format_money(total_amount)
)


# =====================================
# 결과가 없는 경우
# =====================================

if filtered.empty:

    st.info("검색 조건에 해당하는 종목이 없습니다.")
    st.stop()


# =====================================
# TOP 20
# =====================================

st.divider()

st.subheader(
    f"🏆 {investor} 연속 순매수 TOP 20"
)

top = filtered.head(20).copy()


# =====================================
# 순매수 금액 차트
# =====================================

fig = px.bar(
    top.sort_values("net_amount"),
    x="net_amount",
    y="name",
    orientation="h",
    color="entry_type",
    color_discrete_map={
        "신규": "#00A878",
        "기존": "#3977D5"
    },
    hover_data={
        "code": True,
        "days": True,
        "net_amount": ":,.0f"
    },
    labels={
        "net_amount": "순매수 금액(원)",
        "name": "종목",
        "entry_type": "편입 구분"
    }
)

fig.update_layout(
    height=max(450, len(top) * 32),
    margin=dict(
        l=10,
        r=10,
        t=20,
        b=20
    ),
    showlegend=True
)

st.plotly_chart(
    fig,
    use_container_width=True
)


# =====================================
# 랭킹 테이블
# =====================================

st.subheader("📋 종목 순위")

display = top.copy()

display["순매수 금액"] = display[
    "net_amount"
].apply(format_money)

display["순매수 수량"] = display[
    "net_quantity"
].apply(format_quantity)

display["종가"] = display[
    "close"
].apply(format_price)

display["등락률"] = display[
    "change_rate"
].apply(
    lambda x: f"{x:+.2f}%" if pd.notna(x) else "-"
)

display["편입"] = display["entry_type"]

display = display[[
    "rank",
    "rank_change",
    "market",
    "name",
    "code",
    "days",
    "종가",
    "등락률",
    "순매수 수량",
    "순매수 금액",
    "편입"
]]

display = display.rename(
    columns={
        "rank": "순위",
        "rank_change": "순위 변화",
        "market": "시장",
        "name": "종목명",
        "code": "종목코드",
        "days": "연속 순매수 일수"
    }
)

st.dataframe(
    display,
    use_container_width=True,
    hide_index=True
)


# =====================================
# 신규 편입 별도 보기
# =====================================

with st.expander("🆕 신규 편입 종목"):

    new_stocks = filtered[
        filtered["days"] == 3
    ].copy()

    if new_stocks.empty:

        st.info("신규 편입 종목이 없습니다.")

    else:

        st.dataframe(
            new_stocks[[
                "rank",
                "market",
                "name",
                "code",
                "days",
                "net_amount"
            ]].rename(
                columns={
                    "rank": "순위",
                    "market": "시장",
                    "name": "종목명",
                    "code": "종목코드",
                    "days": "연속일",
                    "net_amount": "순매수 금액"
                }
            ),
            use_container_width=True,
            hide_index=True
        )


# =====================================
# 종목 상세 분석
# =====================================

st.divider()

st.subheader("🔎 종목별 상세 분석")

# 시장과 코드를 함께 사용하여 종목 구분
top["selection_key"] = (
    top["market"].astype(str)
    + "_"
    + top["code"].astype(str)
)

options = {
    f"{row['name']} ({row['code']}) - {row['market']}": row["selection_key"]
    for _, row in top.iterrows()
}

selected_name = st.selectbox(
    "상세 분석 종목",
    list(options.keys())
)

selected_key = options[selected_name]

selected = top[
    top["selection_key"] == selected_key
].iloc[0]


# =====================================
# 기본 정보
# =====================================

c1, c2, c3, c4 = st.columns(4)

c1.metric(
    "순위",
    f"{int(selected['rank'])}위"
)

c2.metric(
    "연속 순매수",
    f"{int(selected['days'])}일"
)

c3.metric(
    "최근 종가",
    format_price(selected["close"])
)

c4.metric(
    "누적 순매수 금액",
    format_money(selected["net_amount"])
)


# =====================================
# 편입 상태
# =====================================

if selected["days"] == 3:

    st.success(
        "🆕 신규 편입 · 연속 순매수 정확히 3일"
    )

else:

    st.info(
        f"기존 편입 · 연속 순매수 {int(selected['days'])}일"
    )


# =====================================
# 순위 변화
# =====================================

st.write(
    f"순위 변화: **{selected['rank_change']}**"
)


# =====================================
# 거래일 정보
# =====================================

dates = selected.get("dates", [])

if isinstance(dates, list) and dates:

    st.write(
        "순매수 거래일:",
        " / ".join(map(str, dates))
    )


# =====================================
# 주가 차트
# =====================================

st.subheader("📈 최근 주가 흐름")

history = selected.get(
    "price_history",
    []
)

if isinstance(history, list) and len(history) >= 2:

    price_df = pd.DataFrame(history)

    if {"date", "close"}.issubset(price_df.columns):

        price_df["date"] = pd.to_datetime(
            price_df["date"],
            errors="coerce"
        )

        price_df["close"] = pd.to_numeric(
            price_df["close"],
            errors="coerce"
        )

        price_df = price_df.dropna(
            subset=["date", "close"]
        ).sort_values("date")

        if len(price_df) >= 2:

            fig_price = px.line(
                price_df,
                x="date",
                y="close",
                markers=True,
                title=f"{selected['name']} 최근 주가 흐름",
                labels={
                    "date": "거래일",
                    "close": "종가(원)"
                }
            )

            fig_price.update_layout(
                height=420,
                hovermode="x unified"
            )

            st.plotly_chart(
                fig_price,
                use_container_width=True
            )

            first_price = price_df.iloc[0]["close"]
            last_price = price_df.iloc[-1]["close"]

            if first_price > 0:

                period_change = (
                    (last_price / first_price) - 1
                ) * 100

                st.metric(
                    "차트 기간 주가 변화율",
                    f"{period_change:+.2f}%"
                )

        else:

            st.info("유효한 주가 데이터가 부족합니다.")

    else:

        st.warning("주가 데이터 형식이 올바르지 않습니다.")

else:

    st.info(
        "주가 차트 데이터가 없습니다. "
        "collect_price_history.py 실행을 확인하세요."
    )


# =====================================
# 별도 가격 파일 업데이트 정보
# =====================================

try:

    price_data = load_json(PRICE_FILE)

    if isinstance(price_data, dict):

        st.caption(
            "주가 데이터 최종 업데이트: "
            + str(price_data.get("updated_at", "정보 없음"))
        )

except Exception:

    st.caption("별도 주가 데이터 업데이트 정보를 확인할 수 없습니다.")


# =====================================
# 안내
# =====================================

st.divider()

st.caption(
    "순매수 금액은 거래일별 순매수 수량 × 종가를 합산한 추정치입니다."
)

st.caption(
    "신규 편입은 연속 순매수 정확히 3일, "
    "기존 편입은 4일 이상을 기준으로 합니다."
)

st.caption(
    "이전 순위 비교는 이전 랭킹 파일에 저장된 순위가 있을 때 표시됩니다."
)

st.caption(
    "주가 차트는 최근 수집된 일별 종가 데이터입니다."
)
