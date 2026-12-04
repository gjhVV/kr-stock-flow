import json, re, time
from datetime import datetime
import requests
import pandas as pd

HDR = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Referer": "https://finance.naver.com/",
}

STOCKS = [
    ("005930", "삼성전자", "KOSPI"), ("000660", "SK하이닉스", "KOSPI"),
    ("207940", "삼성바이오로직스", "KOSPI"), ("373220", "LG에너지솔루션", "KOSPI"),
    ("005380", "현대차", "KOSPI"), ("000270", "기아", "KOSPI"),
    ("105560", "KB금융", "KOSPI"), ("055550", "신한지주", "KOSPI"),
    ("068270", "셀트리온", "KOSPI"), ("042660", "한화오션", "KOSPI"),
    ("329180", "HD현대중공업", "KOSPI"), ("034020", "두산에너빌리티", "KOSPI"),
    ("298040", "효성중공업", "KOSPI"), ("009150", "삼성전기", "KOSPI"),
    ("402340", "SK스퀘어", "KOSPI"), ("012450", "한화에어로스페이스", "KOSPI"),
    ("035420", "NAVER", "KOSPI"), ("035720", "카카오", "KOSPI"),
    ("028260", "삼성물산", "KOSPI"), ("015760", "한국전력", "KOSPI"),
    ("247540", "에코프로비엠", "KOSDAQ"), ("086520", "에코프로", "KOSDAQ"),
    ("196170", "알테오젠", "KOSDAQ"), ("277810", "레인보우로보틱스", "KOSDAQ"),
    ("058470", "리노공업", "KOSDAQ"), ("041510", "에스엠", "KOSDAQ"),
    ("035900", "JYP Ent.", "KOSDAQ"), ("293490", "카카오게임즈", "KOSDAQ"),
    ("145020", "휴젤", "KOSDAQ"), ("214150", "클래시스", "KOSDAQ"),
]

def to_num(v):
    s = re.sub(r"[^0-9.\-]", "", str(v))
    return int(float(s)) if s not in ("", "-", ".", "-.") else 0

def get_daily(code, count=60):
    url = f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count={count}&requestType=0"
    r = requests.get(url, headers=HDR, timeout=12)
    r.raise_for_status()
    out = []
    for raw in re.findall(r'<item data="([^"]+)"', r.text):
        p = raw.split("|")
        if len(p) >= 5 and len(p[0]) == 8 and p[0].isdigit():
            out.append({
                "date": f"{p[0][:4]}-{p[0][4:6]}-{p[0][6:8]}",
                "o": int(float(p[1])), "h": int(float(p[2])),
                "l": int(float(p[3])), "c": int(float(p[4])),
            })
    return out

def get_flows(code):
    url = f"https://finance.naver.com/item/frgn.naver?code={code}"
    r = requests.get(url, headers=HDR, timeout=12)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "euc-kr"

    for df in pd.read_html(r.text, flavor="lxml"):
        if df is None or df.empty or len(df.columns) < 7:
            continue
        rows = []
        for _, row in df.iterrows():
            dt_txt = str(row.iloc[0]).strip().replace("-", ".")
            if re.match(r"^\d{4}\.\d{2}\.\d{2}$", dt_txt):
                rows.append((dt_txt, row))
        if len(rows) >= 5:
            top5 = rows[:5][::-1]  # 과거 -> 최신
            dates = [dt[5:].replace(".", "-") for dt, _ in top5]
            closes = [to_num(row.iloc[1]) for _, row in top5]
            inst_q = [to_num(row.iloc[5]) for _, row in top5]
            frgn_q = [to_num(row.iloc[6]) for _, row in top5]

            f_amt = [round((q * c) / 1e8, 1) for q, c in zip(frgn_q, closes)]
            i_amt = [round((q * c) / 1e8, 1) for q, c in zip(inst_q, closes)]
            d_amt = [round((-(q1 + q2) * c) / 1e8, 1) for q1, q2, c in zip(frgn_q, inst_q, closes)]
            return dates, {
                "foreign": f_amt, "inst": i_amt, "indiv": d_amt,
                "pension": [0.0] * 5, "fin": [0.0] * 5,
            }
    return None, None

def streak_info(arr):
    s = 0
    for v in reversed(arr):
        if v > 0:
            s += 1
        else:
            break
    is_new = len(arr) >= 4 and arr[-4] <= 0 and arr[-3] > 0 and arr[-2] > 0 and arr[-1] > 0
    return s, is_new

def main():
    items, latest_dates = [], ["11-30", "12-01", "12-02", "12-03", "12-04"]
    for i, (code, name, mkt) in enumerate(STOCKS, 1):
        try:
            candles = get_daily(code, 60)
            dates, flows = get_flows(code)
            if i <= 3:
                print(f"[DEBUG] {name}({code}): candles={len(candles)}, dates={dates}, flows={flows}")
            if len(candles) < 2 or not dates or not flows:
                continue
            latest_dates = dates
            streaks, new_entries = {}, {}
            for k, arr in flows.items():
                st, nw = streak_info(arr)
                streaks[k], new_entries[k] = st, nw
            c_now, c_prev = candles[-1]["c"], candles[-2]["c"]
            chg = round(((c_now - c_prev) / c_prev) * 100, 2) if c_prev else 0.0
            items.append({
                "code": code, "name": name, "market": mkt,
                "price": c_now, "prevClose": c_prev, "changeRate": chg,
                "dates": dates, "flows": flows, "streaks": streaks,
                "newEntries": new_entries, "daily": candles,
            })
            if i % 10 == 0:
                time.sleep(0.2)
        except Exception as e:
            print(f"[ERR] {name}({code}): {e}")

    print(f"[INFO] 수집 완료 종목 수: {len(items)}")
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump({
            "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M KST"),
            "tradingDays": latest_dates,
            "count": len(items),
            "stocks": items,
        }, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
