import json, re, time
from io import StringIO
from datetime import datetime
import requests
import pandas as pd

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.naver.com/"}
STOCKS = [
    ("005930","삼성전자","KOSPI"),("000660","SK하이닉스","KOSPI"),("207940","삼성바이오로직스","KOSPI"),
    ("373220","LG에너지솔루션","KOSPI"),("005380","현대차","KOSPI"),("000270","기아","KOSPI"),
    ("105560","KB금융","KOSPI"),("055550","신한지주","KOSPI"),("068270","셀트리온","KOSPI"),
    ("042660","한화오션","KOSPI"),("329180","HD현대중공업","KOSPI"),("034020","두산에너빌리티","KOSPI"),
    ("298040","효성중공업","KOSPI"),("009150","삼성전기","KOSPI"),("402340","SK스퀘어","KOSPI"),
    ("012450","한화에어로스페이스","KOSPI"),("035420","NAVER","KOSPI"),("035720","카카오","KOSPI"),
    ("028260","삼성물산","KOSPI"),("015760","한국전력","KOSPI"),("247540","에코프로비엠","KOSDAQ"),
    ("086520","에코프로","KOSDAQ"),("196170","알테오젠","KOSDAQ"),("277810","레인보우로보틱스","KOSDAQ"),
    ("058470","리노공업","KOSDAQ"),("041510","에스엠","KOSDAQ"),("035900","JYP Ent.","KOSDAQ"),
    ("293490","카카오게임즈","KOSDAQ"),("145020","휴젤","KOSDAQ"),("214150","클래시스","KOSDAQ"),
]

def num(v):
    s = re.sub(r"[^0-9.\-]", "", str(v))
    return int(float(s)) if s not in ("", "-", ".", "-.") else 0

def daily(code):
    u = f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count=60&requestType=0"
    t = requests.get(u, headers=HDR, timeout=12).text
    return [{"date": f"{p[0][:4]}-{p[0][4:6]}-{p[0][6:8]}", "o": int(float(p[1])), "h": int(float(p[2])), "l": int(float(p[3])), "c": int(float(p[4]))}
            for raw in re.findall(r'<item data="([^"]+)"', t) for p in [raw.split("|")] if len(p) >= 5 and len(p[0]) == 8 and p[0].isdigit()]

def flows(code, debug=False):
    u = f"https://finance.naver.com/item/frgn.naver?code={code}"
    r = requests.get(u, headers=HDR, timeout=12)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "euc-kr"
    try:
        dfs = pd.read_html(StringIO(r.text), flavor="lxml")
    except Exception as e:
        if debug: print(f"[DBG-ERR] read_html: {e}")
        return None, None

    for idx, df in enumerate(dfs):
        if df is None or df.empty or len(df.columns) < 7:
            continue
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = ["_".join([str(c) for c in col if "Unnamed" not in str(c)]).strip() for col in df.columns]
        rows = [(str(row.iloc[0]).strip().replace("-", "."), row) for _, row in df.iterrows() if re.match(r"^\d{4}\.\d{2}\.\d{2}$", str(row.iloc[0]).strip().replace("-", "."))]
        if len(rows) >= 5:
            if debug:
                print(f"[DBG] table {idx} cols={list(df.columns)} sample={list(rows[0][1])}")
            top5 = rows[:5][::-1]
            dts = [d[5:].replace(".", "-") for d, _ in top5]
            cs = [num(x.iloc[1]) for _, x in top5]
            # 뒤에서부터 또는 5, 6번 열 확인
            c_inst = len(df.columns) - 4 if len(df.columns) >= 9 else 5
            c_frgn = len(df.columns) - 3 if len(df.columns) >= 9 else 6
            iq = [num(x.iloc[c_inst]) for _, x in top5]
            fq = [num(x.iloc[c_frgn]) for _, x in top5]
            return dts, {
                "foreign": [round((q*c)/1e8, 1) for q, c in zip(fq, cs)],
                "inst": [round((q*c)/1e8, 1) for q, c in zip(iq, cs)],
                "indiv": [round((-(a+b)*c)/1e8, 1) for a, b, c in zip(fq, iq, cs)],
                "pension": [0.0]*5,
                "fin": [0.0]*5,
            }
    return None, None

def streak(arr):
    s = 0
    for v in reversed(arr):
        if v > 0: s += 1
        else: break
    return s, len(arr) >= 4 and arr[-4] <= 0 and arr[-3] > 0 and arr[-2] > 0 and arr[-1] > 0

def main():
    out, ldates, z = [], ["11-30","12-01","12-02","12-03","12-04"], [0.0]*5
    nonzero_cnt = 0
    for i, (code, name, mkt) in enumerate(STOCKS, 1):
        try:
            cs = daily(code)
            if len(cs) < 2: continue
            dts, fl = flows(code, debug=(i == 1))
            if not dts or not fl:
                dts, fl = [c["date"][5:] for c in cs[-5:]], {"foreign": z, "inst": z, "indiv": z, "pension": z, "fin": z}
            if any(v != 0.0 for v in fl["foreign"]) or any(v != 0.0 for v in fl["inst"]):
                nonzero_cnt += 1
            ldates = dts
            st, nw = {}, {}
            for k, arr in fl.items(): st[k], nw[k] = streak(arr)
            c0, c1 = cs[-1]["c"], cs[-2]["c"]
            out.append({"code": code, "name": name, "market": mkt, "price": c0, "prevClose": c1, "changeRate": round(((c0-c1)/c1)*100, 2) if c1 else 0.0, "dates": dts, "flows": fl, "streaks": st, "newEntries": nw, "daily": cs})
            if i % 10 == 0: time.sleep(0.2)
        except Exception as e:
            print(f"[ERR] {name}: {type(e).__name__}")
    print(f"[INFO] 수집 완료: {len(out)}종목, 수급 값 반영: {nonzero_cnt}종목")
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump({"updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M KST"), "tradingDays": ldates, "count": len(out), "stocks": out}, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
