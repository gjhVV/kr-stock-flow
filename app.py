
import streamlit as st
import pandas as pd
import plotly.express as px
import json
import os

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

def load_json(path, default):

    if not os.path.exists(path):
        return default

    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    except Exception as e:
        st.error(f"{path} 읽기 실패: {e}")
        st.stop()


# =====================================
# 숫자 포맷
# =====================================

def format_money(value):

    if pd.isna(value):
        return "-"

    return f"{value / 100_000_000:,.2f}억원"


def format_quantity(value):

    if pd.isna(value):
        return "-"

    return f"{value:,.0f}"


# =====================================
# 랭킹 데이터
# =====================================

data = load_json(RANKING_FILE, [])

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
    .str.zfill(6)
)

df["market"] = (
    df["market"]
    .astype(str)
    .str.upper()
)

df["days"] = pd.to_numeric(
    df["days"],
    errors="coerce"
).fillna(0).astype(int)

numeric_columns = [
    "close",
    "net_quantity",
    "net_amount",
    "rank",
    "previous_rank",
    "change",
    "change_rate"
]

for col in numeric_columns:

    if col in df.columns:
        df[col] = pd.to_numeric(
            df[col],
            errors="coerce"
        )

if "previous_rank" not in df.columns:
    df["previous_rank"] = None


# =====================================
# 신규 / 기존 판정
# =====================================

# 거래일 간격과 관계없이 연속 순매수 일수 기준

df["is_new_entry"] = (
    df["days"] == 3
)

df["entry_type"] = df["days"].apply(
    lambda x: "신규" if x == 3 else "기존" if x > 3 else "-"
)


# =====================================
# 이전 순위 변화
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
# 투자자 목록
# =====================================

investor_order = [
    "외국인",
    "기관",
    "개인",
    "금융투자",
    "투신",
    "연기금"
]

available_investors = [
    investor
    for investor in investor_order
    if investor in df["investor"].unique()
]

if not available_investors:
    st.warning("투자자 데이터가 없습니다.")
    st.stop()


# =====================================
# 데이터 업데이트 정보
# =====================================

modified = datetime.fromtimestamp(
    os.path.getmtime(RANKING_FILE),
    tz=ZoneInfo("Asia/Seoul")
)

st.caption(
    f"📅 데이터 파일 수정 시간: "
    f"{modified.strftime('%Y-%m-%d %H:%M:%S')}"
)


# =====================================
# 필터
# =====================================

st.divider()

c1, c2, c3 = st.columns(3)

with c1:

    market = st.selectbox(
        "시장",
        ["전체", "KOSPI", "KOSDAQ"]
    )

with c2:

    investor = st.selectbox(
        "투자자",
        available_investors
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
# 데이터 필터링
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
        filtered["days"] > 3
    ]

if search.strip():

    keyword = search.strip()

    filtered = filtered[
        filtered["name"].astype(str).str.contains(
            keyword,
            case=False,
            na=False
        )
        |
        filtered["code"].str.contains(
            keyword,
            na=False
        )
    ]

filtered = filtered.sort_values(
    "net_amount",
    ascending=False
)


# =====================================
# 요약
# =====================================

st.divider()

total = len(filtered)

new_count = int(
    (filtered["days"] == 3).sum()
)

existing_count = int(
    (filtered["days"] > 3).sum()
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
# TOP 20
# =====================================

st.divider()

st.subheader(
    f"{investor} 연속 순매수 TOP 20"
)

if filtered.empty:

    st.info("해당 조건의 종목이 없습니다.")
    st.stop()

top = filtered.head(20).copy()


# =====================================
# 순매수 차트
# =====================================

fig = px.bar(
    top.sort_values("net_amount"),
    x="net_amount",
    y="name",
    orientation="h",
    color="net_amount",
    color_continuous_scale="Blues",
    labels={
        "net_amount": "순매수 금액(원)",
        "name": "종목"
    },
    hover_data={
        "code": True,
        "days": True,
        "net_amount": ":,.0f"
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
    showlegend=False
)

st.plotly_chart(
    fig,
    use_container_width=True
)


# =====================================
# 종목 순위 테이블
# =====================================

st.subheader("🏆 종목 순위")

display = top.copy()

display["순매수 금액"] = display[
    "net_amount"
].apply(format_money)

display["순매수 수량"] = display[
    "net_quantity"
].apply(format_quantity)

display["종가"] = display[
    "close"
].apply(
    lambda x: f"{x:,.0f}원" if pd.notna(x) else "-"
)

display["등락률"] = display[
    "change_rate"
].apply(
    lambda x: f"{x:+.2f}%" if pd.notna(x) else "-"
)

display["편입"] = display[
    "entry_type"
]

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
# 종목 상세 분석
# =====================================

st.divider()

st.subheader("🔎 종목별 상세 분석")

options = {
    f"{row['name']} ({row['code']})": row["code"]
    for _, row in top.iterrows()
}

selected_name = st.selectbox(
    "상세 분석 종목",
    list(options.keys())
)

selected_code = options[selected_name]

selected = top[
    top["code"] == selected_code
].iloc[0]


# =====================================
# 종목 기본 정보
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
    f"{selected['close']:,.0f}원"
    if pd.notna(selected["close"]) else "-"
)

c4.metric(
    "3일 순매수 금액",
    format_money(selected["net_amount"])
)


# =====================================
# 편입 구분
# =====================================

if selected["days"] == 3:

    st.success("신규 편입 · 연속 순매수 정확히 3일")

elif selected["days"] > 3:

    st.info(
        f"기존 편입 · 연속 순매수 {selected['days']}일"
    )


# =====================================
# 거래일 정보
# =====================================

dates = selected.get("dates", [])

if isinstance(dates, list):

    st.write(
        "거래일:",
        " / ".join(map(str, dates))
    )


# =====================================
# 최근 주가 차트
# =====================================

st.subheader("📊 최근 주가 흐름")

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

        if not price_df.empty:

            fig_price = px.line(
                price_df,
                x="date",
                y="close",
                markers=True,
                labels={
                    "date": "거래일",
                    "close": "종가(원)"
                },
                title=f"{selected['name']} 주가 차트"
            )

            fig_price.update_layout(
                height=400,
                hovermode="x unified"
            )

            st.plotly_chart(
                fig_price,
                use_container_width=True
            )

        else:
            st.info("유효한 주가 데이터가 없습니다.")

    else:
        st.warning("주가 데이터 형식이 올바르지 않습니다.")

else:
    st.info(
        "주가 차트 데이터가 없습니다. "
        "collect_price_history.py 실행을 확인하세요."
    )


# =====================================
# 가격 데이터 별도 파일 연결 확인
# =====================================

price_data = load_json(
    PRICE_FILE,
    {}
)

if isinstance(price_data, dict):

    stocks = price_data.get(
        "stocks",
        {}
    )

    key = (
        f"{selected['market']}_"
        f"{selected_code}"
    )

    if key in stocks:

        st.caption(
            f"주가 데이터 최종 업데이트: "
            f"{price_data.get('updated_at', '정보 없음')}"
        )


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
    "주가 차트는 최근 수집된 일별 종가 데이터입니다."
)
