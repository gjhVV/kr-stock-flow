import json
import re
import time
from datetime import datetime
import requests
import pandas as pd

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Referer": "https://finance.naver.com/",
}

UNIVERSE = [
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
    ("012450", "한화에어로스페이스", "KOSPI"),
    ("035420", "NAVER", "KOSPI"),
    ("035720", "카카오", "KOSPI"),
    ("028260", "삼성물산", "KOSPI"),
    ("015760", "한국전력", "KOSPI"),
    ("247540", "에코프로비엠", "KOSDAQ"),
    ("086520", "에코프로", "KOSDAQ"),
    ("196170", "알테오젠", "KOSDAQ"),
    ("277810", "레인보우로보틱스", "KOSDAQ"),
    ("058470", "리노공업", "KOSDAQ"),
    ("041510", "에스엠", "KOSDAQ"),
    ("035900", "JYP Ent.", "KOSDAQ"),
    ("293490", "카카오게임즈", "KOSDAQ"),
    ("145020", "휴젤", "KOSDAQ"),
    ("214150", "클래시스", "KOSDAQ"),
]


def fetch_naver_daily(code, count=60):
    url = (
        f"https://fchart.stock.naver.com/sise.nhn"
        f"?symbol={code}&timeframe=day&count={count}&requestType=0"
    )
    resp = requests.get(url, headers=HEADERS, timeout=12)
    resp.raise_for_status()
    items = re.findall(r'<item data="([^"]+)"', resp.text)
    candles = []
    for raw in items:
        parts = raw.split("|")
        if len(parts) < 5:
            continue
        d_str, o, h, l, c = parts[:5]
        if len(d_str) == 8 and d_str.isdigit():
            candles.append({
                "date": f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:8]}",
                "o": int(float(o)),
                "h": int(float(h)),
                "l": int(float(l)),
                
