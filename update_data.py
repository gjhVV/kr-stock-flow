import json
from datetime import datetime, timedelta
from pykrx import stock
import pandas as pd

def get_recent_trading_days(n=5):
    end = datetime.now()
    start = end - timedelta(days=20)
    df = stock.get_market_ohlcv_by_date(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), "005930")
    return [d.strftime("%Y%m%d") for d in df.index[-n:]]

def main():
    days = get_recent_trading_days(5)  # [D-4, D-3, D-2, D-1, D-0]
    d0 = days[-1]
    
    # 코스피 + 코스닥 시가총액 상위 종목 대상 (속도 최적화: 상위 150개)
    tickers_kospi = stock.get_market_ticker_list(d0, market="KOSPI")[:100]
    tickers_kosdaq = stock.get_market_ticker_list(d0, market="KOSDAQ")[:50]
    targets = [(t, "KOSPI") for t in tickers_kospi] + [(t, "KOSDAQ") for t in tickers_kosdaq]

    results = []
    start_chart = (datetime.strptime(d0, "%Y%m%d") - timedelta(days=365)).strftime("%Y%m%d")

    for ticker, market in targets:
        try:
            name = stock.get_market_ticker_name(ticker)
            # 1. 일봉(최근 60일), 주봉, 월봉 실제 시세 수집
            ohlcv_d = stock.get_market_ohlcv_by_date(start_chart, d0, ticker)
            if len(ohlcv_d) < 5:
                continue

            # 2. 최근 5거래일 투자자별 순매수 거래대금(원 -> 억 원 변환)
            inv_df = stock.get_market_trading_value_by_date(days[0], d0, ticker)
            if len(inv_df) < 5:
                continue

            # 컬럼 매핑 (외국인합계, 기관합계, 연기금등, 금융투자, 개인)
            flows = {
                "foreign": [round(v / 1e8, 1) for v in inv_df["외국인합계"].tolist()[-5:]],
                "inst":    [round(v / 1e8, 1) for v in inv_df["기관합계"].tolist()[-5:]],
                "pension": [round(v / 1e8, 1) for v in inv_df["연기금등"].tolist()[-5:]] if "연기금등" in inv_df else [0]*5,
                "fin":     [round(v / 1e8, 1) for v in inv_df["금융투자"].tolist()[-5:]] if "금융투자" in inv_df else [0]*5,
                "indiv":   [round(v / 1e8, 1) for v in inv_df["개인"].tolist()[-5:]]
            }

            # 3. 3일 이상 연속 순매수 & D-0 신규 편입 판정
            def check_streak(arr):
                streak = 0
                for v in reversed(arr):
                    if v > 0:
                        streak += 1
                    else:
                        break
                # D-3는 매수 아님(<=0)이고 D-2, D-1, D-0 연속 매수(>0)이면 신규 편입
                is_new_3d = (len(arr) >= 4 and arr[-4] <= 0 and arr[-3] > 0 and arr[-2] > 0 and arr[-1] > 0)
                return streak, is_new_3d

            streaks = {}
            new_entries = {}
            for k, arr in flows.items():
                s, is_new = check_streak(arr)
                streaks[k] = s
                new_entries[k] = is_new

            # 한 주체라도 3일 이상 매수인 경우만 저장
            if max(streaks.values()) >= 3:
                last_row = ohlcv_d.iloc[-1]
                prev_row = ohlcv_d.iloc[-2]
                
                # 일봉 최근 30개 추출
                daily_candles = [
                    {
                        "date": idx.strftime("%Y-%m-%d"),
                        "o": int(r["시가"]), "h": int(r["고가"]),
                        "l": int(r["저가"]), "c": int(r["종가"]), "v": int(r["거래량"])
                    }
                    for idx, r in ohlcv_d.tail(30).iterrows()
                ]

                results.append({
                    "code": ticker,
                    "name": name,
                    "market": market,
                    "price": int(last_row["종가"]),
                    "prevClose": int(prev_row["종가"]),
                    "changeRate": round(((last_row["종가"] - prev_row["종가"]) / prev_row["종가"]) * 100, 2),
                    "dates": [f"{d[4:6]}-{d[6:8]}" for d in days],
                    "flows": flows,
                    "streaks": streaks,
                    "newEntries": new_entries,
                    "daily": daily_candles
                })
        except Exception:
            continue

    output = {
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M KST"),
        "tradingDays": days,
        "count": len(results),
        "stocks": results
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()

