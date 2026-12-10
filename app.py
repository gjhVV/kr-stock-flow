import json
import math
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import (
    APP_ICON,
    INVESTORS,
    MARKETS,
    PRICE_HISTORY_FILE,
    RANKING_FILE,
    STOCK_LIST_FILE,
)


st.set_page_config(
    page_title="순매수 랭킹 | 모바일 HTS",
    page_icon=APP_ICON or "📈",
    layout="centered",
    initial_sidebar_state="collapsed",
)


st.markdown(
    """
<style>
.stApp {
    background: #f3f6fa;
    color: #1e293b;
}
.block-container {
    max-width: 680px;
    padding: 0.75rem 0.75rem 3rem;
}
header[data-testid="stHeader"] {
    background: transparent;
}
.m-header {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 14px 16px;
    margin-bottom: 10px;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.03);
}
.m-title {
    font-size: 20px;
    font-weight: 800;
    letter-spacing: -0.5px;
    margin: 0;
}
.m-sub {
    font-size: 11px;
    color: #64748b;
    margin-top: 4px;
}
.stButton > button {
    min-height: 42px;
    border-radius: 10px;
    font-weight: 700;
    font-size: 13px;
}
div[data-testid="stCheckbox"] label {
    padding: 4px 0;
    font-weight: 700;
}
.stock-card {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 14px 15px;
    margin-bottom: 8px;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.03);
}
.card-top {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 8px;
}
.card-rank {
    display: inline-block;
    background: #eef2ff;
    color: #1d4ed8;
    font-weight: 800;
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 6px;
    margin-right: 6px;
}
.card-name {
    font-size: 16px;
    font-weight: 800;
    color: #0f172a;
    text-decoration: none;
}
.card-meta {
    font-size: 11px;
    color: #64748b;
    margin-top: 3px;
}
.card-price-row {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    margin-top: 10px;
    padding-bottom: 8px;
    border-bottom: 1px solid #f1f5f9;
}
.card-price {
    font-size: 21px;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
}
.pos-val {
    color: #e53935;
    font-weight: 700;
}
.neg-val {
    color: #2563eb;
    font-weight: 700;
}
.flat-val {
    color: #64748b;
    font-weight: 700;
}
.pill-row {
    margin-top: 9px;
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
}
.streak-pill {
    display: inline-block;
    padding: 3px 8px;
    border-radius: 6px;
    background: #fff1f2;
    color: #e11d48;
    border: 1px solid #fecdd3;
    font-size: 11px;
    font-weight: 800;
}
.normal-pill {
    display: inline-block;
    padding: 3px 8px;
    border-radius: 6px;
    background: #eff6ff;
    color: #1d4ed8;
    border: 1px solid #dbeafe;
    font-size: 11px;
    font-weight: 700;
}
.card-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
    margin-top: 10px;
    background: #f8fafc;
    border-radius: 10px;
    padding: 9px 11px;
}
.grid-label {
    font-size: 10px;
    color: #64748b;
}
.grid-val {
    font-size: 13px;
    font-weight: 800;
    margin-top: 2px;
    font-variant-numeric: tabular-nums;
}
.card-footer {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 9px;
    font-size: 11px;
    color: #64748b;
}
.card-footer a {
    color: #1769e0;
    font-weight: 700;
    text-decoration: none;
}
@media (min-width: 900px) {
    .block-container {
        max-width: 1100px;
    }
}
</style>
""",
    unsafe_allow_html=True,
)


def to_number(value):
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        num = float(str(value).replace(",", "").strip())
        return num if math.isfinite(num) else None
    except (ValueError, TypeError, OverflowError):
        return None


def fmt_money(value):
    num = to_number(value)
    if num is None:
        return "-"
    return f"{round(num):,}원"


def fmt_qty(value):
    num = to_number(value)
    if num is None:
        return "-"
    return f"{round(num):,}"


def fmt_rate(value):
    num = to_number(value)
    if num is None:
        return "-"
    sign = "+" if num > 0 else ("-" if num < 0 else "")
    return f"{sign}{abs(num):.2f}%"


def fmt_signed_won(value):
    num = to_number(value)
    if num is None:
        return "-"
    if num > 0:
        return f"▲ +{round(num):,}원"
    if num < 0:
        return f"▼ -{abs(round(num)):,}원"
    return "― 0원"


def fmt_kst(value):
    if not value:
        return "-"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.strftime("%m-%d %H:%M")
    except ValueError:
        return str(value)


def normalize_code(value):
    if value is None:
        return None
    code = str(value).strip().upper()
    if code.endswith(".0") and code[:-2].isdigit():
        code = code[:-2]
    if code.isdigit() and 1 <= len(code) <= 6:
        code = code.zfill(6)
    if len(code) == 6 and code != "000000" and code.isalnum():
        return code
    return None


@st.cache_data(ttl=60, show_spinner=False)
def read_json_cached(path_str: str, mtime_ns: int):
    path = Path(path_str)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def load_json_file(path: Path):
    path = Path(path)
    if not path.exists():
        return None
    try:
        return read_json_cached(str(path), path.stat().st_mtime_ns)
    except OSError:
        return None


def normalize_history(history):
    if not isinstance(history, list):
        return []
    by_date = {}
    for item in history:
        if not isinstance(item, dict):
            continue
        date_str = str(item.get("date") or item.get("localTradedAt") or "")[:10]
        close = to_number(item.get("close") if item.get("close") is not None else item.get("closePrice"))
        if date_str and close is not None and close > 0:
            by_date[date_str] = {"date": date_str, "close": close}
    return [by_date[d] for d in sorted(by_date)][-23:]


def calc_streak_from_rows(rows_for_investor):
    if not rows_for_investor:
        return 0

    explicit_streaks = []
    for r in rows_for_investor:
        for k in ("streak", "buy_streak", "consecutive_buy_days"):
            v = to_number(r.get(k))
            if v is not None and v >= 0:
                explicit_streaks.append(int(v))
    if explicit_streaks:
        return max(explicit_streaks)

    sorted_rows = sorted(
        [r for r in rows_for_investor if r.get("date")],
        key=lambda r: str(r.get("date")),
    )
    if not sorted_rows:
        latest_qty = to_number(rows_for_investor[-1].get("net_quantity"))
        return 1 if (latest_qty is not None and latest_qty > 0) else 0

    streak = 0
    for r in reversed(sorted_rows):
        qty = to_number(r.get("net_quantity"))
        amt = to_number(r.get("net_amount"))
        val = qty if qty is not None else amt
        if val is not None and val > 0:
            streak += 1
        else:
            break
    return streak


@st.cache_data(ttl=60, show_spinner=False)
def load_prepared_stocks(ranking_mtime: int, price_mtime: int, rt_mtime: int):
    ranking_raw = load_json_file(RANKING_FILE)
    if ranking_raw is None:
        return None, None, None

    if isinstance(ranking_raw, list):
        ranking_rows = ranking_raw
        ranking_updated_at = None
    elif isinstance(ranking_raw, dict):
        ranking_rows = (
            ranking_raw.get("rows")
            if isinstance(ranking_raw.get("rows"), list)
            else ranking_raw.get("stocks")
            if isinstance(ranking_raw.get("stocks"), list)
            else []
        )
        ranking_updated_at = ranking_raw.get("updated_at")
    else:
        ranking_rows = []
        ranking_updated_at = None

    price_data = load_json_file(PRICE_HISTORY_FILE)
    price_map = {}
    price_updated_at = None
    if isinstance(price_data, dict):
        price_updated_at = price_data.get("updated_at")
        raw_stocks = price_data.get("stocks")
        if isinstance(raw_stocks, dict):
            for k, v in raw_stocks.items():
                code = normalize_code(v.get("code") if isinstance(v, dict) else k)
                if code and isinstance(v, dict):
                    price_map[code] = v
        elif isinstance(raw_stocks, list):
            for v in raw_stocks:
                if isinstance(v, dict):
                    code = normalize_code(v.get("code"))
                    if code:
                        price_map[code] = v

    rt_path = Path(RANKING_FILE).parent / "realtime_prices.json"
    rt_data = load_json_file(rt_path)
    rt_map = {}
    rt_updated_at = None
    if isinstance(rt_data, dict):
        rt_updated_at = rt_data.get("updated_at")
        items = rt_data.get("stocks")
        if isinstance(items, list):
            for row in items:
                if not isinstance(row, dict):
                    continue
                code = normalize_code(row.get("code"))
                price = to_number(row.get("price"))
                if code and price is not None and price > 0:
                    rt_map[code] = {
                        "price": price,
                        "previous_close": to_number(row.get("previous_close")),
                        "change": to_number(row.get("change")),
                        "change_rate": to_number(row.get("change_rate")),
                    }

    grouped = {}
    for row in ranking_rows:
        if not isinstance(row, dict):
            continue
        investor = str(row.get("investor") or "").strip()
        if investor not in INVESTORS:
            continue

        code = normalize_code(row.get("code"))
        market = str(row.get("market") or "").strip().upper()
        if not code or market not in MARKETS:
            continue

        key = f"{market}_{code}"
        if key not in grouped:
            p_info = price_map.get(code, {})
            hist = normalize_history(
                row.get("price_history") if row.get("price_history") else p_info.get("price_history")
            )
            latest_p = p_info.get("latest") if isinstance(p_info.get("latest"), dict) else {}

            base_close = (
                to_number(row.get("close"))
                or to_number(latest_p.get("close"))
                or (hist[-1]["close"] if hist else 0.0)
                or 0.0
            )
            base_change = to_number(row.get("change"))
            base_rate = to_number(row.get("change_rate"))

            if base_change is None and len(hist) >= 2:
                base_change = hist[-1]["close"] - hist[-2]["close"]
            if base_rate is None and len(hist) >= 2 and hist[-2]["close"] > 0:
                base_rate = (hist[-1]["close"] - hist[-2]["close"]) / hist[-2]["close"] * 100

            grouped[key] = {
                "code": code,
                "name": str(row.get("name") or p_info.get("name") or code).strip(),
                "market": market,
                "close": base_close,
                "change": base_change,
                "change_rate": base_rate,
                "rank": to_number(row.get("rank")) or 999999,
                "price_history": hist,
                "series_by_investor": {inv: [] for inv in INVESTORS},
            }

        item = grouped[key]
        r_rank = to_number(row.get("rank"))
        if r_rank is not None and r_rank > 0:
            item["rank"] = min(item["rank"], r_rank)

        if not item["price_history"]:
            p_info = price_map.get(code, {})
            item["price_history"] = normalize_history(
                row.get("price_history") if row.get("price_history") else p_info.get("price_history")
            )

        item["series_by_investor"][investor].append(row)

    stocks_list = []
    for item in grouped.values():
        code = item["code"]
        rt = rt_map.get(code)
        close_val = item["close"]
        change_val = item["change"]
        rate_val = item["change_rate"]
        price_source = "종가"

        if rt:
            close_val = rt["price"]
            price_source = "현재가"
            if rt["change"] is not None:
                change_val = rt["change"]
            elif rt["previous_close"] is not None:
                change_val = close_val - rt["previous_close"]

            if rt["change_rate"] is not None:
                rate_val = rt["change_rate"]
            elif rt["previous_close"] and rt["previous_close"] > 0:
                rate_val = (close_val - rt["previous_close"]) / rt["previous_close"] * 100

        latest_rows = {}
        streaks = {}
        dates = []

        for inv in INVESTORS:
            inv_rows = sorted(
                item["series_by_investor"][inv],
                key=lambda r: str(r.get("date") or ""),
            )
            streaks[inv] = calc_streak_from_rows(inv_rows)
            if inv_rows:
                latest_rows[inv] = inv_rows[-1]
                d_str = str(inv_rows[-1].get("date") or "")[:10]
                if d_str:
                    dates.append(d_str)

        stocks_list.append(
            {
                "code": item["code"],
                "name": item["name"],
                "market": item["market"],
                "close": close_val,
                "change": change_val,
                "change_rate": rate_val,
                "rank": item["rank"],
                "price_history": item["price_history"],
                "price_source": price_source,
                "latest_rows": latest_rows,
                "streaks": streaks,
                "last_date": max(dates) if dates else "-",
            }
        )

    return stocks_list, ranking_updated_at, (rt_updated_at or price_updated_at)


def is_net_buying(stock, inv):
    row = stock["latest_rows"].get(inv)
    if not row:
        return False
    qty = to_number(row.get("net_quantity"))
    amt = to_number(row.get("net_amount"))
    val = qty if qty is not None else amt
    return val is not None and val > 0


def is_three_day_streak(stock, inv):
    return is_net_buying(stock, inv) and stock["streaks"].get(inv, 0) >= 3


def get_qualified_investors(stock, selected_investors, require_3day):
    result = []
    for inv in selected_investors:
        if not is_net_buying(stock, inv):
            continue
        if require_3day and not is_three_day_streak(stock, inv):
            continue
        result.append(inv)
    return result


def build_sparkline(history):
    if not history or len(history) < 2:
        return None
    df_h = pd.DataFrame(history)
    first = float(df_h.iloc[0]["close"])
    last = float(df_h.iloc[-1]["close"])
    color = "#e53935" if last >= first else "#2563eb"

    fig = go.Figure(
        go.Scatter(
            x=df_h["date"],
            y=df_h["close"],
            mode="lines",
            line=dict(color=color, width=2.2),
            fill="tozeroy",
            fillcolor="rgba(229, 57, 53, 0.07)" if last >= first else "rgba(37, 99, 235, 0.07)",
            hovertemplate="%{x}: %{y:,.0f}원<extra></extra>",
        )
    )
    fig.update_layout(
        height=46,
        margin=dict(l=0, r=0, t=2, b=2),
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
    )
    return fig


def render_badges_html(stock, qualified):
    if not qualified:
        return "-"
    parts = []
    for inv in qualified:
        streak = stock["streaks"].get(inv, 0)
        cls = "streak-pill" if streak >= 3 else "normal-pill"
        label = f"🔥 {inv} {streak}일" if streak >= 3 else (f"{inv} {streak}일" if streak == 2 else inv)
        parts.append(f'<span class="{cls}">{label}</span>')
    return "".join(parts)


# ==========================================
# 데이터 로딩
# ==========================================

r_path = Path(RANKING_FILE)
p_path = Path(PRICE_HISTORY_FILE)
rt_path = r_path.parent / "realtime_prices.json"

r_mtime = r_path.stat().st_mtime_ns if r_path.exists() else 0
p_mtime = p_path.stat().st_mtime_ns if p_path.exists() else 0
rt_mtime = rt_path.stat().st_mtime_ns if rt_path.exists() else 0

stocks, ranking_updated_at, price_updated_at = load_prepared_stocks(r_mtime, p_mtime, rt_mtime)

st.markdown(
    f"""
<div class="m-header">
    <div class="m-title">📈 투자자별 순매수 랭킹</div>
    <div class="m-sub">수급 갱신 {fmt_kst(ranking_updated_at)} · 주가 갱신 {fmt_kst(price_updated_at)}</div>
</div>
""",
    unsafe_allow_html=True,
)

if stocks is None:
    st.error(f"수급 데이터 파일을 찾을 수 없습니다: {RANKING_FILE}")
    st.stop()

if not stocks:
    st.warning("수집된 투자자 수급 데이터가 없습니다. 먼저 수집 작업을 실행해 주세요.")
    st.stop()

# ==========================================
# 상태 초기화
# ==========================================

if "match_count" not in st.session_state:
    st.session_state.match_count = 0
if "sort_key" not in st.session_state:
    st.session_state.sort_key = "net_amount"
if "sort_desc" not in st.session_state:
    st.session_state.sort_desc = True
if "display_limit" not in st.session_state:
    st.session_state.display_limit = 30

# ==========================================
# 모바일 최적화 상단 컨트롤
# ==========================================

s_col1, s_col2 = st.columns([3.5, 1])
with s_col1:
    search_query = st.text_input(
        "종목 검색",
        placeholder="종목명 또는 코드 검색",
        label_visibility="collapsed",
    ).strip().lower()
with s_col2:
    if st.button("↻ 갱신", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

# 매수자 선택 (1개 / 2개 / 3개 자유 선택)
inv_cols = st.columns(3)
selected_investors = []
for idx, inv in enumerate(INVESTORS):
    if inv_cols[idx].checkbox(inv, value=True, key=f"m_inv_{inv}"):
        selected_investors.append(inv)

three_day_only = st.toggle(
    "🔥 각 선택 매수자 3일 연속 순매수만 보기",
    value=False,
    key="m_3day_toggle",
)

if not selected_investors:
    st.info("매수자를 1개 이상 선택하세요.")
    st.stop()

# 시장 탭
market_choice = st.radio(
    "시장",
    ["전체"] + list(MARKETS),
    horizontal=True,
    label_visibility="collapsed",
)

# ==========================================
# 조건 필터링 & 집계
# ==========================================

base_filtered = [
    s
    for s in stocks
    if (market_choice == "전체" or s["market"] == market_choice)
    and (not search_query or search_query in s["name"].lower() or search_query in s["code"].lower())
]

evaluated = []
for s in base_filtered:
    qual = get_qualified_investors(s, selected_investors, three_day_only)
    evaluated.append(
        {
            "stock": s,
            "qualified": qual,
            "qual_count": len(qual),
            "all_selected_ok": len(qual) == len(selected_investors),
        }
    )

double_total = sum(1 for item in evaluated if item["qual_count"] >= 2)
triple_total = sum(1 for item in evaluated if item["qual_count"] == 3)
primary_total = (
    sum(1 for item in evaluated if item["all_selected_ok"])
    if len(selected_investors) >= 2
    else sum(1 for item in evaluated if item["qual_count"] >= 1)
)

prefix = "3일연속 " if three_day_only else ""
if len(selected_investors) == 1:
    lbl0 = f"{prefix}선택 1개"
elif len(selected_investors) == 2:
    lbl0 = f"{prefix}2개 모두"
else:
    lbl0 = f"{prefix}선택 해당"

c1, c2, c3 = st.columns(3)
with c1:
    if st.button(f"{lbl0}\n{primary_total:,}개", key="m_card_0", use_container_width=True):
        st.session_state.match_count = 0
        st.session_state.display_limit = 30
with c2:
    if st.button(f"{prefix}2개 이상\n{double_total:,}개", key="m_card_2", use_container_width=True):
        st.session_state.match_count = 2
        st.session_state.display_limit = 30
with c3:
    if st.button(f"{prefix}3개 모두\n{triple_total:,}개", key="m_card_3", use_container_width=True):
        st.session_state.match_count = 3
        st.session_state.display_limit = 30

active_rows = []
for item in evaluated:
    if st.session_state.match_count == 2:
        matched_ok = item["qual_count"] >= 2
    elif st.session_state.match_count == 3:
        matched_ok = item["qual_count"] == 3
    else:
        matched_ok = item["all_selected_ok"] if len(selected_investors) == 2 else (item["qual_count"] >= 1)

    if not matched_ok:
        continue

    s = item["stock"]
    qual = item["qualified"]
    total_qty = 0.0
    total_amt = 0.0
    max_streak = 0

    for inv in qual:
        row = s["latest_rows"].get(inv, {})
        total_qty += to_number(row.get("net_quantity")) or 0.0
        total_amt += to_number(row.get("net_amount")) or 0.0
        st_val = s["streaks"].get(inv, 0)
        if st_val > max_streak:
            max_streak = st_val

    active_rows.append(
        {
            "code": s["code"],
            "name": s["name"],
            "market": s["market"],
            "close": s["close"],
            "change": s["change"] if s["change"] is not None else 0.0,
            "change_rate": s["change_rate"] if s["change_rate"] is not None else 0.0,
            "price_source": s["price_source"],
            "matched": qual,
            "matched_count": len(qual),
            "net_quantity": total_qty,
            "net_amount": total_amt,
            "max_streak": max_streak,
            "display_rank": s["rank"],
            "last_date": s["last_date"],
            "price_history": s["price_history"],
            "stock_obj": s,
        }
    )

# 정렬 바
sort_options = {
    "net_amount": "순매수 금액순",
    "net_quantity": "순매수 수량순",
    "max_streak": "연속 순매수일순",
    "change_rate": "등락률순",
    "close": "현재가순",
    "name": "종목명순",
}
sc1, sc2, sc3 = st.columns([2.2, 1, 1.3])
with sc1:
    chosen_sort = st.selectbox(
        "정렬",
        list(sort_options.keys()),
        index=list(sort_options.keys()).index(st.session_state.sort_key),
        format_func=lambda k: sort_options[k],
        label_visibility="collapsed",
    )
    st.session_state.sort_key = chosen_sort
with sc2:
    if st.button("↓ 내림" if st.session_state.sort_desc else "↑ 오름", use_container_width=True):
        st.session_state.sort_desc = not st.session_state.sort_desc
        st.rerun()
with sc3:
    view_mode = st.selectbox(
        "보기",
        ["카드", "표"],
        label_visibility="collapsed",
    )

active_rows.sort(
    key=lambda r: (
        str(r.get(st.session_state.sort_key) or "")
        if st.session_state.sort_key in {"name", "last_date"}
        else float(to_number(r.get(st.session_state.sort_key)) or 0.0)
    ),
    reverse=st.session_state.sort_desc,
)

st.caption(f"조건 일치 종목: **{len(active_rows):,}개**")

# ==========================================
# 결과 렌더링 (기본 모바일 카드 / 선택 시 표)
# ==========================================

if not active_rows:
    st.info("선택한 조건에 맞는 종목이 없습니다.")
elif view_mode == "카드":
    visible_rows = active_rows[: st.session_state.display_limit]
    for idx, r in enumerate(visible_rows, start=1):
        badges_html = render_badges_html(r["stock_obj"], r["matched"])
        chg_cls = "pos-val" if r["change"] > 0 else ("neg-val" if r["change"] < 0 else "flat-val")
        naver_link = f"https://m.stock.naver.com/domestic/stock/{r['code']}/total?domesticStockExchange=KRX"

        st.markdown(
            f"""
            <div class="stock-card">
                <div class="card-top">
                    <div>
                        <span class="card-rank">{idx}</span>
                        <a class="card-name" href="{naver_link}" target="_blank">{r['name']}</a>
                        <div class="card-meta">{r['code']} · {r['market']} · {r['last_date']}</div>
                    </div>
                    <span class="normal-pill">{r['price_source']}</span>
                </div>
                <div class="card-price-row">
                    <span class="card-price">{fmt_money(r['close']) if r['close'] > 0 else '주가 없음'}</span>
                    <span class="{chg_cls}" style="font-size:13px;">{fmt_signed_won(r['change'])} ({fmt_rate(r['change_rate'])})</span>
                </div>
                <div class="pill-row">{badges_html}</div>
                <div class="card-grid">
                    <div>
                        <div class="grid-label">순매수 수량</div>
                        <div class="grid-val pos-val">{fmt_qty(r['net_quantity'])}</div>
                    </div>
                    <div>
                        <div class="grid-label">순매수 금액</div>
                        <div class="grid-val pos-val">{fmt_money(r['net_amount'])}</div>
                    </div>
                </div>
                <div class="card-footer">
                    <span>최대 연속 {r['max_streak']}일</span>
                    <a href="{naver_link}" target="_blank">네이버 증권 →</a>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        spark = build_sparkline(r["price_history"])
        if spark is not None:
            st.plotly_chart(spark, use_container_width=True, config={"displayModeBar": False})

    if len(active_rows) > st.session_state.display_limit:
        remaining = len(active_rows) - st.session_state.display_limit
        if st.button(f"더 보기 ({remaining:,}개 남음)", use_container_width=True):
            st.session_state.display_limit += 30
            st.rerun()
else:
    table_df = pd.DataFrame(
        [
            {
                "순위": idx,
                "종목명": f"{r['name']} ({r['code']})",
                "시장": r["market"],
                "현재가": fmt_money(r["close"]) if r["close"] > 0 else "-",
                "등락률": fmt_rate(r["change_rate"]),
                "매수자": ", ".join(f"{inv}({r['stock_obj']['streaks'].get(inv, 0)}일)" for inv in r["matched"]),
                "순매수 수량": fmt_qty(r["net_quantity"]),
                "순매수 금액": fmt_money(r["net_amount"]),
                "거래일": r["last_date"],
            }
            for idx, r in enumerate(active_rows, start=1)
        ]
    )
    st.dataframe(table_df, use_container_width=True, hide_index=True)
