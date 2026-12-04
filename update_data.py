import json
import re
from datetime import datetime, timedelta
import requests
import FinanceDataReader as fdr
import pandas as pd

HEADERS = {"User-Agent": "Mozilla/5.0"}

FALLBACK_UNIVERSE = [
    ("005930", "삼성전자", "KOSPI"),
    ("000660", "SK하이닉스", "KOSPI"),
    ("207940", "삼성바이오로직스", "KOSPI"),
    ("373220", "LG에너지솔루션", "KOSPI"),
    ("005380", "현대차", "KOSPI"),
    ("000270", "기아", "KOSPI"),
    ("105560", "KB금융", "KOSPI"),
    ("055550", "신한지주", "KOSPI"),
    ("068270", "셀트리온", "KOSPI"),
    ("042660", "한화오션", "KOSPI"),
    ("329180", "HD현대중공업", "KOSPI"),
    ("034020", "두산에너빌리티", "KOSPI"),
    ("298040", "효성중공업", "KOSPI"),
    ("009150", "삼성전기", "KOSPI"),
    ("402340", "SK스퀘어", "KOSPI"),
    ("247540", "에코프로비엠", "KOSDAQ"),
    ("086520", "에코프로", "KOSDAQ"),
    ("196170", "알테오젠", "KOSDAQ"),
    ("277810", "레인보우로보틱스", "KOSDAQ"),
    ("058470", "리노공업", "KOSDAQ"),
]


def get_universe(limit=60):
    try:
        krx = fdr.StockListing("KRX")
        if krx is not None and not krx.empty:
            code_col = "Code" if "Code" in krx.columns else "Symbol"
            name_col = "Name" if "Name" in krx.columns else None
            mkt_col = "Market" if "Market" in krx.columns else None
            rows = []
            for _, r in krx.head(limit).iterrows():
                code = str(r[code_col]).zfill(6)
                name = str(r[name_col]) if name_col else code
                mkt = str(r[mkt_col]) if mkt_col else "KRX"
                rows.append((code, name, mkt))
            if rows:
                return rows
    except Exception as e:
        print(f"[WARN] StockListing 실패, 기본 우량주 사용: {e}")
    return FALLBACK_UNIVERSE


def fetch_naver_daily(code, count=35):
    url = f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count={count}&requestType=0"
    resp = requests.get(url, headers=HEADERS, timeout=10)
    resp.raise_for_status()
    items = re.findall(r'<item data="([^"]+)"', resp.text)
    candles = []
    for raw in items:
        parts = raw.split("|")
        if len(parts) < 5:
            continue
        d_str, o, h, l, c = parts[:5]
        if len(d_str) == 8:
            candles.append({
                "date": f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:8]}",
                "o": int(float(o)),
                "h": int(float(h)),
                "l": int(float(l)),
                "c": int(float(c)),
            })
    return candles


def fetch_naver_investor_5d(code):
    url = f"https://finance.naver.com/item/frgn.naver?code={code}"
    resp = requests.get(url, headers=HEADERS, timeout=10)
    resp.raise_for_status()
    tables = pd.read_html(resp.text, flavor="lxml")
    for df in tables:
        if df.empty or len(df.columns) < 7:
            continue
        # 날짜 | 종가 | 전일비 | 등락률 | 거래량 | 기관(순매매량) | 외국인(순매매량) 형태 탐색
        valid_rows = []
        for _, row in df.iterrows():
            dt_txt = str(row.iloc[0]).strip()
            if re.match(r"^\d{4}\.\d{2}\.\d{2}$", dt_txt):
                valid_rows.append(row)
        if len(valid_rows) >= 5:
            sub = pd.DataFrame(valid_rows[:5]).iloc[::-1]  # 오래된 날 -> 최신 날
            dates = [str(r.iloc[0]).strip()[5:].replace(".", "-") for _, r in sub.iterrows()]

            def to_num_list(col_idx):
                out = []
                for _, r in sub.iterrows():
                    s = str(r.iloc[col_idx]).replace(",", "").replace("+", "").strip()
                    try:
                        out.append(int(float(s)))
                    except Exception:
                        out.append(0)
                return out

            # 네이버 frgn 표 기준: [5]=기관 순매매량(주), [6]=외국인 순매매량(주) -> 억 원 근사 환산
            inst_qty = to_num_list(5)
            frgn_qty = to_num_list(6)
            close_list = to_num_list(1)
            return dates, {
                "foreign": [round((q * p) / 1e8, 1) for q, p in zip(frgn_qty, close_list)],
                "inst": [round((q * p) / 1e8, 1) for q, p in zip(inst_qty, close_list)],
                "indiv": [round((-(q1 + q2) * p) / 1e8, 1) for q1, q2, p in zip(frgn_qty, inst_qty, close_list)],
                "pension": [0.0] * 5,
                "fin": [0.0] * 5,
            }
    return None, None


def calc_streak_and_new3(arr):
    streak = 0
    for v in reversed(arr):
        if v > 0:
            streak += 1
        else:
            break
    is_new_3d = len(arr) >= 4 and arr[-4] <= 0 and arr[-3] > 0 and arr[-2] > 0 and arr[-1] > 0
    return streak, is_new_3d


def main():
    universe = get_universe(limit=50)
    results = []
    latest_dates = ["11-30", "12-01", "12-02", "12-03", "12-04"]

    for code, name, market in universe:
        try:
            candles = fetch_naver_daily(code, count=35)
            if len(candles) < 2:
                continue
            dates, flows = fetch_naver_investor_5d(code)
            if not dates or not flows:
                continue
            latest_dates = dates

            streaks = {}
            new_entries = {}
            for k, arr in flows.items():
                s, is_new = calc_streak_and_new3(arr)
                streaks[k] = s
                new_entries[k] = is_new

            cur_close = candles[-1]["c"]
            prev_close = candles[-2]["c"]
            chg_rate = round(((cur_close - prev_close) / prev_close) * 100, 2) if prev_close else 0.0

            results.append({
                "code": code,
                "name": name,
                "market": market,
                "price": cur_close,
                "prevClose": prev_close,
                "changeRate": chg_rate,
                "dates": dates,
                "flows": flows,
                "streaks": streaks,
                "newEntries": new_entries,
                "daily": candles,
            })
        except Exception as e:
            print(f"[SKIP] {name}({code}): {e}")
            continue

    print(f"[INFO] 수집 완료 종목 수: {len(results)}")
    output = {
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M KST"),
        "tradingDays": latest_dates,
        "count": len(results),
        "stocks": results,
    }
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
