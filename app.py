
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

st.title("📈 투자자별 연속 순매수 랭킹")
st.caption("네이버 증권 데이터 기반 · KOSPI / KOSDAQ")

FILE = "data/ranking.json"

# =====================================
# 데이터 불러오기
# =====================================

if not os.path.exists(FILE):
    st.warning("아직 수집된 데이터가 없습니다.")
    st.stop()

try:
    with open(FILE, encoding="utf-8") as f:
        data = json.load(f)

except Exception as e:
    st.error(f"데이터 파일 읽기 실패: {e}")
    st.stop()

if not isinstance(data, list) or not data:
    st.info("조건에 해당하는 종목이 없습니다.")
    st.stop()

df = pd.DataFrame(data)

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
    st.error(
        f"ranking.json 필수 항목 누락: {missing}"
    )
    st.stop()

# =====================================
# 데이터 정리
# =====================================

df["code"] = (
    df["code"]
    .astype(str)
    .str.zfill(6)
)

for col in [
    "days",
    "close",
    "net_quantity",
    "net_amount",
    "rank",
    "change",
    "change_rate"
]:
    if col in df.columns:
        df[col] = pd.to_numeric(
            df[col],
            errors="coerce"
        )

if "is_new_entry" not in df.columns:
    df["is_new_entry"] = False

df["is_new_entry"] = (
    df["is_new_entry"]
    .fillna(False)
    .astype(bool)
)

# =====================================
# 필터
# =====================================

markets = ["전체", "KOSPI", "KOSDAQ"]

investor_order = [
    "외국인",
    "기관",
    "개인"
]

available_investors = [
    investor
    for investor in investor_order
    if investor in df["investor"].unique()
]

c1, c2, c3 = st.columns(3)

with c1:
    market = st.selectbox(
        "시장",
        markets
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
        filtered["is_new_entry"]
    ]

elif entry_filter == "기존":
    filtered = filtered[
        ~filtered["is_new_entry"]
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
    filtered["is_new_entry"].sum()
)

existing_count = total - new_count

c1, c2, c3 = st.columns(3)

c1.metric("검색 종목", f"{total:,}개")
c2.metric("신규 편입", f"{new_count:,}개")
c3.metric("기존 편입", f"{existing_count:,}개")

st.divider()

# =====================================
# TOP 20
# =====================================

st.subheader(
    f"{investor} 연속 순매수 TOP 20"
)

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
    height=max(400, len(top) * 32),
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
# 상세 테이블
# =====================================

st.subheader("종목 상세")

display_columns = [
    "rank",
    "market",
    "name",
    "code",
    "days",
    "close",
    "net_quantity",
    "net_amount",
    "is_new_entry",
    "dates"
]

result = top[display_columns].copy()

result = result.rename(
    columns={
        "rank": "순위",
        "market": "시장",
        "name": "종목명",
        "code": "종목코드",
        "days": "연속 순매수 일수",
        "close": "현재 종가",
        "net_quantity": "3일 순매수 수량",
        "net_amount": "3일 순매수 금액",
        "is_new_entry": "신규 편입",
        "dates": "거래일"
    }
)

result["신규 편입"] = (
    result["신규 편입"]
    .map({
        True: "신규",
        False: "기존"
    })
)

st.dataframe(
    result,
    use_container_width=True,
    hide_index=True
)

# =====================================
# 안내
# =====================================

st.caption(
    "순매수 금액은 순매수 수량 × 종가로 계산한 추정치입니다."
)

st.caption(
    "신규 편입은 연속 순매수 3일, "
    "기존 편입은 3일 초과를 기준으로 합니다."
)
