
import streamlit as st
import pandas as pd
import plotly.express as px
import json
import os

st.set_page_config(
    page_title="국내 투자자 순매수 랭킹",
    page_icon="📈",
    layout="wide"
)

st.title("📈 투자자별 3일 연속 순매수")
st.caption("네이버 증권 데이터 기반 · KOSPI / KOSDAQ")

FILE = "data/ranking.json"

if not os.path.exists(FILE):
    st.warning("아직 수집된 데이터가 없습니다.")
    st.stop()

with open(FILE, encoding="utf-8") as f:
    data = json.load(f)

df = pd.DataFrame(data)

if df.empty:
    st.info("조건에 해당하는 종목이 없습니다.")
    st.stop()

markets = ["전체", "KOSPI", "KOSDAQ"]
investors = sorted(df["investor"].unique())

c1, c2 = st.columns(2)

with c1:
    market = st.selectbox("시장", markets)

with c2:
    investor = st.selectbox(
        "투자자",
        investors
    )

filtered = df.copy()

if market != "전체":
    filtered = filtered[
        filtered["market"] == market
    ]

filtered = filtered[
    filtered["investor"] == investor
].sort_values("net_amount", ascending=False)

st.subheader(f"{investor} 순매수 TOP 20")

if filtered.empty:
    st.info("해당 조건의 종목이 없습니다.")
    st.stop()

top = filtered.head(20).copy()

top["순매수 금액(억원)"] = (
    top["net_amount"] / 100_000_000
)

fig = px.bar(
    top.sort_values("net_amount"),
    x="net_amount",
    y="name",
    orientation="h",
    color="net_amount",
    color_continuous_scale="Blues",
    labels={
        "net_amount": "3일 누적 순매수 금액(원)",
        "name": "종목"
    }
)

fig.update_layout(
    height=max(400, len(top) * 32),
    margin=dict(l=10, r=10, t=20, b=20),
    showlegend=False
)

st.plotly_chart(fig, use_container_width=True)

st.dataframe(
    top[[
        "rank", "market", "name",
        "code", "net_quantity",
        "net_amount", "dates"
    ]].rename(columns={
        "rank": "순위",
        "market": "시장",
        "name": "종목",
        "code": "종목코드",
        "net_quantity": "3일 순매수 수량",
        "net_amount": "3일 순매수 금액(원)",
        "dates": "거래일"
    }),
    use_container_width=True,
    hide_index=True
)

st.caption(
    "순매수 금액은 순매수 수량 × 거래일별 종가로 계산한 추정치입니다."
)

