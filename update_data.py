import json
import time
from datetime import datetime, timedelta
from pykrx import stock
import pandas as pd


def get_recent_trading_days(n=5):
    end = datetime.now()
    start = end - timedelta(days=25)
    df = stock.get_market_ohlcv_by_date(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), "005930")
    if df is None or df.empty:
        return ["20261130", "20261201", "20261202", "20261203", "20261204"]
    days = [d.strftime("%Y%m%d") for d in df.index[-n:]]
    return days if len(days) == n else ["20261130", "20261201", "20261202", "20261203", "20261204"]


def pick_col(df, candidates):
    for c in candidates:
        if c in df.columns:
            return c
    return None


def calc_streak_and_new3(arr):
    streak = 0
    for v in reversed(arr):
        if v > 0:
            streak += 1
        else:
            break
    is_new_3d = (
        len(arr) >= 4
        and arr[-4] <= 0
        and arr[-3] > 0
        and arr[-2] > 0
        and arr[-1] > 0
    )
    return streak, is_new_3d


def main():
    days = get_recent_trading_days(5)
    d0 = days[-1]
    print(f"[INFO] 기준 거래일: {days}")

    tickers_kospi = stock.get_market_ticker_list(d0, market="KOSPI")[:60]
    tickers_kosdaq = stock.get_market_ticker_list(d0, market="KOSDAQ")[:30]
    targets = [(t, "KOSPI") for t in tickers_kospi] + [(t, "KOSDAQ") for t in tickers_kosdaq]
    print(f"[INFO] 대상 종목 수: {len(targets)}")

    start_chart = (datetime.strptime(d0, "%Y%m%d") - timedelta(days=400)).strftime("%Y%m%d")
    results = []
    ok_inv_count = 0

    for idx, (ticker, market) in enumerate(targets, start=1):
        try:
            name = stock.get_market_ticker_name(ticker) or ticker
            ohlcv_d = stock.get_market_ohlcv_by_date(start_chart, d0, ticker)
            if ohlcv_d is None or len(ohlcv_d) < 5:
                continue

            inv_df = stock.get_market_trading_value_by_date(days[0], d0, ticker)
            if inv_df is None or len(inv_df) < 5:
                continue

            col_f = pick_col(inv_df, ["외국인합계", "외국인"])
            col_i = pick_col(inv_df, ["기관합계", "기관"])
            col_p = pick_col(inv_df, ["연기금등", "연기금"])
            col_fin = pick_col(inv_df, ["금융투자"])
            col_ind = pick_col(inv_df, ["개인"])

            if not col_f or not col_i or not col_ind:
                if idx <= 3:
                    print(f"[WARN] {name}({ticker}) 투자자 컬럼 누락: {list(inv_df.columns)}")
                continue

            ok_inv_count += 1
            flows = {
                "foreign": [round(float(v) / 1e8, 1) for v in inv_df[col_f].tolist()[-5:]],
                "inst": [round(float(v) / 1e8, 1) for v in inv_df[col_i].tolist()[-5:]],
                "indiv": [round(float(v) / 1e8, 1) for v in inv_df[col_ind].tolist()[-5:]],
                "pension": [round(float(v) / 1e8, 1) for v in inv_df[col_p].tolist()[-5:]] if col_p else [0.0] * 5,
                "fin": [round(float(v) / 1e8, 1) for v in inv_df[col_fin].tolist()[-5:]] if col_fin else [0.0] * 5,
            }

            streaks = {}
            new_entries = {}
            for k, arr in flows.items():
                s, is_new = calc_streak_and_new3(arr)
                streaks[k] = s
                new_entries[k] = is_new

            if max(streaks.values()) >= 3:
                last_row = ohlcv_d.iloc[-1]
                prev_row = ohlcv_d.iloc[-2]
                prev_close = float(prev_row["종가"])
                cur_close = float(last_row["종가"])
                chg_rate = round(((cur_close - prev_close) / prev_close) * 100, 2) if prev_close else 0.0

                daily_candles = [
                    {
                        "date": dt.strftime("%Y-%m-%d"),
                        "o": int(r["시가"]),
                        "h": int(r["고가"]),
                        "l": int(r["저가"]),
                        "c": int(r["종가"]),
                    }
                    for dt, r in ohlcv_d.tail(40).iterrows()
                ]

                results.append({
                    "code": ticker,
                    "name": name,
                    "market": market,
                    "price": int(cur_close),
                    "prevClose": int(prev_close),
                    "changeRate": chg_rate,
                    "dates": [f"{d[4:6]}-{d[6:8]}" for d in days],
                    "flows": flows,
                    "streaks": streaks,
                    "newEntries": new_entries,
                    "daily": daily_candles,
                })

            if idx % 15 == 0:
                time.sleep(0.2)
        except Exception as e:
            if idx <= 5:
                print(f"[ERR] {ticker} 처리 오류: {e}")
            continue

    print(f"[INFO] 투자자 수급 정상 조회 종목: {ok_inv_count}개, 3일+ 연속순매수 추출: {len(results)}개")

    output = {
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M KST"),
        "tradingDays": days,
        "count": len(results),
        "stocks": results,
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
