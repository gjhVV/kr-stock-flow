import json
import math
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import (
    APP_ICON,
    APP_TITLE,
    BASE_DIR,
    INVESTORS,
    MARKETS,
    PAGE_LAYOUT,
    PRICE_HISTORY_FILE,
    RANKING_FILE,
    STOCK_LIST_FILE,
)


st.set_page_config(
    page_title="투자자별 순매수 랭킹 | HTS",
    page_icon=APP_ICON or "📈",
    layout=PAGE_LAYOUT or "wide",
)


st.markdown(
    """
<style>
.stApp {
    background: #f3f6fa;
    color: #202b3c;
}
.block-container {
    max-width: 1650px;
    padding-top: 1.2rem;
    padding-bottom: 3rem;
}
.hts-header {
    background: #ffffff;
    border: 1px solid #e5eaf0;
    border-radius: 10px;
    padding: 16px 20px;
    margin-bottom: 14px;
}
.hts-title {
    font-size: 22px;
    font-weight: 800;
    margin: 0;
    letter-spacing: -0.6px;
}
.hts-sub {
    color: #8490a2;
    font-size: 12px;
    margin-top: 4px;
}
.streak-pill {
    display: inline-block;
    padding: 2px 7px;
    margin: 1px 2px;
    border-radius: 4px;
    background: #fff0f0;
    color: #e53935;
    border: 1px solid #fad2d2;
    font-size: 11px;
    font-weight: 700;
}
.normal-pill {
    display: inline-block;
    padding: 2px 7px;
    margin: 1px 2px;
    border-radius: 4px;
    background: #edf4ff;
    color: #1769e0;
    font-size: 11px;
    font-weight: 600;
}
.pos-val {
    color: #e53935;
    font-weight: 700;
}
.neg-val {
    color: #2563eb;
    font-weight: 700;
}
.mobile-card {
    background: #ffffff;
    border: 1px solid #e5eaf0;
    border-radius: 10px;
    padding: 14px;
    margin-bottom: 10px;
}
.mobile-card-title {
    font-size: 15px;
    font-weight: 800;
}
.mobile-card-sub {
    font-size: 11px;
    color: #8490a2;
    margin-top: 2px;
}
.mobile-card-price {
    font-size: 20px;
    font-weight: 800;
    margin: 8px 0 4px;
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
        return dt.strftime("%Y-%m-%d %H:%M:%S")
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
    """일자별 순매수 수량/금액 이력에서 최근일 기준 연속 순매수 일수를 계산합니다."""
    if not rows_for_investor:
        return 0

    # 직접 streak 값이 명시된 경우 우선 반영
    explicit_streaks = []
    for r in rows_for_investor:
        for k in ("streak", "buy_streak", "consecutive_buy_days"):
            v = to_number(r.get(k))
            if v is not None and v >= 0:
                explicit_streaks.append(int(v))
    if explicit_streaks:
        return max(explicit_streaks)

    # 날짜별 이력을 정렬하여 뒤에서부터 순매수(> 0) 연속 일수 계산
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


def build_realtime_map():
    rt_path = Path(RANKING_FILE).parent / "realtime_prices.json"
    rt_data = load_json_file(rt_path)
    rt_map = {}
    updated_at = None

    if isinstance(rt_data, dict):
        updated_at = rt_data.get("updated_at")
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
    return rt_map, updated_at


def build_price_history_map():
    price_data = load_json_file(PRICE_HISTORY_FILE)
    result = {}
    updated_at = None

    if isinstance(price_data, dict):
        updated_at = price_data.get("updated_at")
        raw_stocks = price_data.get("stocks")
        if isinstance(raw_stocks, dict):
            for k, v in raw_stocks.items():
                code = normalize_code(v.get("code") if isinstance(v, dict) else k)
                if code and isinstance(v, dict):
                    result[code] = v
        elif isinstance(raw_stocks, list):
            for v in raw_stocks:
                if isinstance(v, dict):
                    code = normalize_code(v.get("code"))
                    if code:
                        result[code] = v
    return result, updated_at


def build_stocks(ranking_rows, price_map, rt_map):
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
        price_source = "종가 이력"

        if rt:
            close_val = rt["price"]
            price_source = "실시간 주가"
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
                **item,
                "close": close_val,
                "change": change_val,
                "change_rate": rate_val,
                "price_source": price_source,
                "latest_rows": latest_rows,
                "streaks": streaks,
                "last_date": max(dates) if dates else "-",
            }
        )

    return stocks_list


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
            line=dict(color=color, width=2),
            hovertemplate="%{x}: %{y:,.0f}원<extra></extra>",
        )
    )
    fig.update_layout(
        height=55,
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
        label = f"{inv} ({streak}일)" if streak >= 2 else inv
        parts.append(f'<span class="{cls}">{label}</span>')
    return "".join(parts)


# ==========================================
# 헤더 및 데이터 로딩
# ==========================================

st.markdown(
    """
<div class="hts-header">
    <div class="hts-title">📈 투자자별 순매수 랭킹</div>
    <div class="hts-sub">외국인 · 기관 · 개인 수급 분석 시스템 · 1/2/3개 매수자 자유 선택 · 3일 연속 순매수 지원</div>
</div>
""",
    unsafe_allow_html=True,
)

ranking_raw = load_json_file(RANKING_FILE)
universe_raw = load_json_file(STOCK_LIST_FILE)
price_map, price_updated_at = build_price_history_map()
rt_map, rt_updated_at = build_realtime_map()

if ranking_raw is None:
    st.error(f"수급 데이터 파일을 찾을 수 없습니다: {RANKING_FILE}")
    st.stop()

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

if not ranking_rows:
    st.warning("수집된 투자자 수급 데이터가 없습니다. 먼저 수집 작업을 실행해 주세요.")
    st.stop()

stocks = build_stocks(ranking_rows, price_map, rt_map)

# ==========================================
# 필터 및 조건 상태
# ==========================================

if "match_count" not in st.session_state:
    st.session_state.match_count = 0
if "selected_market" not in st.session_state:
    st.session_state.selected_market = "전체"
if "sort_key" not in st.session_state:
    st.session_state.sort_key = "net_amount"
if "sort_desc" not in st.session_state:
    st.session_state.sort_desc = True

top_c1, top_c2 = st.columns([4, 1])
with top_c1:
    search_query = st.text_input(
        "종목 검색",
        placeholder="종목명 또는 6자리 종목코드 검색",
        label_visibility="collapsed",
    ).strip().lower()
with top_c2:
    if st.button("↻ 새로고침", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

opt_c1, opt_c2, opt_c3 = st.columns([2.2, 1.8, 1.5])
with opt_c1:
    st.caption("매수자 선택 (1개 · 2개 · 3개 자유 선택)")
    inv_cols = st.columns(3)
    selected_investors = []
    for idx, inv in enumerate(INVESTORS):
        checked = inv_cols[idx].checkbox(inv, value=True, key=f"inv_chk_{inv}")
        if checked:
            selected_investors.append(inv)

with opt_c2:
    st.caption("연속 순매수 조건")
    three_day_only = st.checkbox(
        "🔥 각 선택 매수자 3일 연속 순매수만 보기",
        value=False,
        key="three_day_streak_chk",
    )

with opt_c3:
    st.caption("시장 선택")
    market_choice = st.radio(
        "시장",
        ["전체"] + list(MARKETS),
        horizontal=True,
        label_visibility="collapsed",
        key="market_radio",
    )
    st.session_state.selected_market = market_choice

# ==========================================
# 집계 및 요약 카드 (1 / 2 / 3개 선택 대응)
# ==========================================

if not selected_investors:
    st.info("매수자를 1개 이상 선택하세요.")
    st.stop()

base_filtered = [
    s
    for s in stocks
    if (st.session_state.selected_market == "전체" or s["market"] == st.session_state.selected_market)
    and (
        not search_query
        or search_query in s["name"].lower()
        or search_query in s["code"].lower()
    )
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
    lbl0 = f"{prefix}선택 1개 충족"
elif len(selected_investors) == 2:
    lbl0 = f"{prefix}선택 2개 모두 충족"
else:
    lbl0 = f"{prefix}선택 매수자 해당"

m1, m2, m3 = st.columns(3)
with m1:
    st.metric(lbl0, f"{primary_total:,}")
    if st.button("선택 조건 보기", key="btn_card_0", use_container_width=True):
        st.session_state.match_count = 0
with m2:
    st.metric(f"{prefix}2개 이상 순매수", f"{double_total:,}")
    if st.button("2개 이상 보기", key="btn_card_2", use_container_width=True):
        st.session_state.match_count = 2
with m3:
    st.metric(f"{prefix}3개 모두 순매수", f"{triple_total:,}")
    if st.button("3개 모두 보기", key="btn_card_3", use_container_width=True):
        st.session_state.match_count = 3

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

# ==========================================
# 정렬
# ==========================================

sort_c1, sort_c2, sort_c3 = st.columns([2, 1.2, 1.8])
sort_options = {
    "net_amount": "순매수 금액순",
    "net_quantity": "순매수 수량순",
    "max_streak": "최대 연속 순매수일순",
    "change_rate": "등락률순",
    "close": "현재가순",
    "name": "종목명순",
    "matched_count": "충족 매수자 수순",
    "display_rank": "원본 순위순",
    "last_date": "거래일순",
}
with sort_c1:
    chosen_sort = st.selectbox(
        "정렬 기준",
        list(sort_options.keys()),
        index=list(sort_options.keys()).index(st.session_state.sort_key),
        format_func=lambda k: sort_options[k],
    )
    st.session_state.sort_key = chosen_sort
with sort_c2:
    dir_label = "↓ 내림차순" if st.session_state.sort_desc else "↑ 오름차순"
    if st.button(dir_label, use_container_width=True):
        st.session_state.sort_desc = not st.session_state.sort_desc
        st.rerun()
with sort_c3:
    st.caption(
        f"결과: **{len(active_rows):,}개** · 수급 갱신: {fmt_kst(ranking_updated_at)} · 주가 갱신: {fmt_kst(rt_updated_at or price_updated_at)}"
    )

active_rows.sort(
    key=lambda r: (
        str(r.get(st.session_state.sort_key) or "")
        if st.session_state.sort_key in {"name", "last_date"}
        else float(to_number(r.get(st.session_state.sort_key)) or 0.0)
    ),
    reverse=st.session_state.sort_desc,
)

# ==========================================
# 테이블 및 모바일 카드 뷰
# ==========================================

view_mode = st.radio(
    "보기 방식",
    ["표 보기", "카드 보기(모바일 최적화)"],
    horizontal=True,
    label_visibility="collapsed",
)

if not active_rows:
    st.info("선택한 매수자 및 3일 연속 순매수 조건에 맞는 종목이 없습니다.")
else:
    if view_mode == "표 보기":
        html_rows = []
        for idx, r in enumerate(active_rows, start=1):
            badges_html = render_badges_html(r["stock_obj"], r["matched"])
            chg_cls = "pos-val" if r["change"] > 0 else ("neg-val" if r["change"] < 0 else "")
            naver_link = f"https://m.stock.naver.com/domestic/stock/{r['code']}/total?domesticStockExchange=KRX"
            html_rows.append(
                f"""
                <tr>
                    <td style="text-align:center;">{idx}</td>
                    <td><a href="{naver_link}" target="_blank" style="font-weight:700;text-decoration:none;color:#202b3c;">{r['name']}</a><br><span style="font-size:10px;color:#8490a2;">{r['code']}</span></td>
                    <td style="text-align:center;">{r['market']}</td>
                    <td style="text-align:right;font-weight:700;">{fmt_money(r['close']) if r['close'] > 0 else '-'}<br><span style="font-size:10px;color:#8490a2;">{r['price_source']}</span></td>
                    <td style="text-align:right;" class="{chg_cls}">{fmt_rate(r['change_rate'])}<br><span style="font-size:10px;">{fmt_signed_won(r['change'])}</span></td>
                    <td>{badges_html}</td>
                    <td style="text-align:right;" class="pos-val">{fmt_qty(r['net_quantity'])}</td>
                    <td style="text-align:right;" class="pos-val">{fmt_money(r['net_amount'])}</td>
                    <td style="text-align:center;">{r['last_date']}</td>
                </tr>
                """
            )

        st.markdown(
            f"""
            <div style="overflow-x:auto;background:#fff;border:1px solid #e5eaf0;border-radius:10px;">
                <table style="width:100%;border-collapse:collapse;font-size:12px;">
                    <thead>
                        <tr style="background:#f5f7fa;border-bottom:1px solid #dfe5ed;color:#5d697c;">
                            <th style="padding:11px;text-align:center;">순위</th>
                            <th style="padding:11px;text-align:left;">종목명</th>
                            <th style="padding:11px;text-align:center;">시장</th>
                            <th style="padding:11px;text-align:right;">현재가</th>
                            <th style="padding:11px;text-align:right;">등락률</th>
                            <th style="padding:11px;text-align:left;">충족 매수자 (연속일)</th>
                            <th style="padding:11px;text-align:right;">순매수 수량</th>
                            <th style="padding:11px;text-align:right;">순매수 금액</th>
                            <th style="padding:11px;text-align:center;">거래일</th>
                        </tr>
                    </thead>
                    <tbody>{''.join(html_rows)}</tbody>
                </table>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        for idx, r in enumerate(active_rows[:50], start=1):
            badges_html = render_badges_html(r["stock_obj"], r["matched"])
            chg_cls = "pos-val" if r["change"] > 0 else ("neg-val" if r["change"] < 0 else "")
            with st.container():
                st.markdown(
                    f"""
                    <div class="mobile-card">
                        <div class="mobile-card-title">{idx}. {r['name']}</div>
                        <div class="mobile-card-sub">{r['code']} · {r['market']} · 거래일 {r['last_date']}</div>
                        <div class="mobile-card-price">{fmt_money(r['close']) if r['close'] > 0 else '주가 없음'}</div>
                        <div class="{chg_cls}" style="font-size:12px;">{fmt_signed_won(r['change'])} ({fmt_rate(r['change_rate'])})</div>
                        <div style="margin-top:8px;">{badges_html}</div>
                        <div style="margin-top:8px;font-size:12px;">순매수 수량: <b>{fmt_qty(r['net_quantity'])}</b> · 순매수 금액: <b>{fmt_money(r['net_amount'])}</b></div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                spark = build_sparkline(r["price_history"])
                if spark is not None:
                    st.plotly_chart(spark, use_container_width=True, config={"displayModeBar": False})
