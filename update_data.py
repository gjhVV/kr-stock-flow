import io, json, os, re, time
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import requests

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.naver.com/"}
KST = ZoneInfo("Asia/Seoul")
MIN_SUCCESS_RATIO = 0.5  # 수집 성공률이 이보다 낮으면 data.json을 덮어쓰지 않음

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

session = requests.Session()
session.headers.update(HDR)


def fetch(url, retries=3, timeout=12):
    """상태코드 확인 + 재시도(백오프). 실패 시 예외를 그대로 던진다."""
    last = None
    for attempt in range(retries):
        try:
            r = session.get(url, timeout=timeout)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            last = e
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
    raise last


def to_num(v):
    """숫자 변환. 결측은 None (0과 구분)."""
    s = str(v).replace(",", "").replace("+", "").replace("\xa0", "").strip()
    if not s or s in ("-", "N/A", "nan", "None"):
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def get_daily(code, count=60):
    url = f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count={count}&requestType=0"
    txt = fetch(url).text
    out = []
    for raw in re.findall(r'<item data="([^"]+)"', txt):
        p = raw.split("|")
        if len(p) >= 5 and len(p[0]) == 8 and p[0].isdigit():
            out.append({
                "date": f"{p[0][:4]}-{p[0][4:6]}-{p[0][6:8]}",
                "o": int(float(p[1])), "h": int(float(p[2])),
                "l": int(float(p[3])), "c": int(float(p[4])),
            })
    out.sort(key=lambda d: d["date"])
    return out


def col_name(col):
    """MultiIndex 컬럼도 하나의 문자열로 합친다."""
    return "".join(map(str, col)) if isinstance(col, tuple) else str(col)


def get_flows(code):
    """반환: (dates(MM-DD), fullDates(YYYY-MM-DD), flows) 또는 (None, None, None)"""
    url = f"https://finance.naver.com/item/frgn.naver?code={code}"
    r = fetch(url)
    html = r.content.decode("euc-kr", errors="replace")

    # 진단: 표가 없는 응답이면 상태코드/길이/앞부분을 SKIP 로그에 남긴다
    if "<table" not in html:
        raise ValueError(f"표 없음 status={r.status_code} len={len(html)} head={html[:200]!r}")

    for df in pd.read_html(io.StringIO(html), flavor="lxml"):
        if df is None or df.empty or len(df.columns) < 7:
            continue

        # 헤더 검증: 5번=기관, 6번=외국인 이어야 한다 (사이트 개편 시 조용히 어긋나는 것 방지)
        names = [col_name(c) for c in df.columns]
        if "기관" not in names[5] or "외국인" not in names[6]:
            continue

        rows = [row for _, row in df.iterrows()
                if re.match(r"^\d{4}\.\d{2}\.\d{2}$", str(row.iloc[0]).strip())]
        if len(rows) < 5:
            continue

        sub = pd.DataFrame(rows[:5]).iloc[::-1]  # 과거 → 최신 순
        raw_dates = [str(row.iloc[0]).strip() for _, row in sub.iterrows()]
        full_dates = [d.replace(".", "-") for d in raw_dates]
        dates = [d[5:] for d in full_dates]
        closes = [to_num(row.iloc[1]) for _, row in sub.iterrows()]
        inst_q = [to_num(row.iloc[5]) for _, row in sub.iterrows()]
        frgn_q = [to_num(row.iloc[6]) for _, row in sub.iterrows()]

        if any(v is None for v in closes + inst_q + frgn_q):
            raise ValueError("수급 표에 결측값 포함")

        f_amt = [round((q * c) / 1e8, 1) for q, c in zip(frgn_q, closes)]
        i_amt = [round((q * c) / 1e8, 1) for q, c in zip(inst_q, closes)]
        # 개인 = -(외국인+기관): 기타법인 등이 섞인 추정치
        d_amt = [round((-(q1 + q2) * c) / 1e8, 1) for q1, q2, c in zip(frgn_q, inst_q, closes)]

        flows = {
            "foreign": f_amt, "inst": i_amt, "indiv": d_amt,
            "pension": [None] * 5,  # 네이버 frgn 페이지에 없는 데이터 (UI에서 '데이터 없음' 처리)
            "fin": [None] * 5,
        }
        return dates, full_dates, flows
    return None, None, None


def streak_info(arr):
    """연속 순매수 일수, 3일 연속 신규 진입 여부. 결측(None)이 있으면 (0, False)."""
    if any(v is None for v in arr):
        return 0, False
    s = 0
    for v in reversed(arr):
        if v > 0:
            s += 1
        else:
            break
    is_new = len(arr) >= 4 and arr[-4] <= 0 and arr[-3] > 0 and arr[-2] > 0 and arr[-1] > 0
    return s, is_new


def main():
    items, skipped = [], []

    for code, name, mkt in STOCKS:
        try:
            candles = get_daily(code, 60)
            dates, full_dates, flows = get_flows(code)

            if len(candles) < 2:
                skipped.append((name, "일봉 데이터 부족"))
                continue
            if not dates or not flows:
                skipped.append((name, "수급 표를 찾지 못함"))
                continue

            streaks, new_entries = {}, {}
            for k, arr in flows.items():
                streaks[k], new_entries[k] = streak_info(arr)

            c_now, c_prev = candles[-1]["c"], candles[-2]["c"]
            chg = round(((c_now - c_prev) / c_prev) * 100, 2) if c_prev else 0.0

            items.append({
                "code": code, "name": name, "market": mkt,
                "price": c_now, "prevClose": c_prev, "changeRate": chg,
                "dates": dates, "fullDates": full_dates,
                "flows": flows, "streaks": streaks, "newEntries": new_entries,
                "daily": candles,
            })
        except Exception as e:
            skipped.append((name, f"{type(e).__name__}: {e}"))
        finally:
            time.sleep(0.4)  # 성공/실패/continue 모두에서 호출 간격 유지

    print(f"[INFO] 수집 완료: {len(items)}/{len(STOCKS)}")
    for name, reason in skipped:
        print(f"[SKIP] {name}: {reason}")

    if not items or len(items) / len(STOCKS) < MIN_SUCCESS_RATIO:
        raise SystemExit("[ABORT] 수집 성공률이 낮아 data.json을 덮어쓰지 않습니다.")

    # 종목별 거래일이 다를 수 있으니(거래정지 등) 가장 많은 쪽을 기준으로 삼는다
    date_counter = Counter(tuple(zip(it["dates"], it["fullDates"])) for it in items)
    common = date_counter.most_common(1)[0][0]
    trading_days = [d for d, _ in common]
    trading_days_full = [f for _, f in common]

    payload = {
        "updatedAt": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
        "tradingDays": trading_days,
        "tradingDaysFull": trading_days_full,
        "count": len(items),
        "skipped": [{"name": n, "reason": r} for n, r in skipped],
        "note": "individual = -(foreign + institution) 추정치, 금액 = 순매매량 x 종가 기준 추정",
        "stocks": items,
    }

    # 원자적 교체: 쓰는 도중 실패해도 기존 data.json 보존
    with open("data.json.tmp", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace("data.json.tmp", "data.json")
    print("[INFO] data.json 저장 완료")


if __name__ == "__main__":
    main()
