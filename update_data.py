"""
KIS Open API 기반 국내주식 데이터 수집기
- 기존 Naver Finance 스크래핑 제거
- KIS REST API로 일봉 및 종목별 투자자 매매동향 조회
- data.json 구조는 기존 index.html 호환을 최대한 유지

환경변수(.env 또는 GitHub Secrets):
  KIS_APP_KEY
  KIS_APP_SECRET
  KIS_BASE_URL=https://openapi.koreainvestment.com:9443  # 실전
  # 모의투자는 https://openapivts.koreainvestment.com:29443

설치:
  pip install requests python-dotenv
"""

import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ---------------------------------------------------------------------
# 설정
# ---------------------------------------------------------------------
APP_KEY = os.getenv("KIS_APP_KEY", "").strip()
APP_SECRET = os.getenv("KIS_APP_SECRET", "").strip()
BASE_URL = os.getenv(
    "KIS_BASE_URL", "https://openapi.koreainvestment.com:9443"
).rstrip("/")

# KRX 기준. 필요하면 "UN"(통합), "NX"(NXT)로 변경
MARKET_DIV_CODE = os.getenv("KIS_MARKET_DIV_CODE", "J")

TOKEN_URL = f"{BASE_URL}/oauth2/tokenP"
DAILY_URL = f"{BASE_URL}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"
FLOW_URL = f"{BASE_URL}/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily"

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

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "kr-stock-flow/2.0"})
_ACCESS_TOKEN = None
_TOKEN_EXPIRES_AT = 0


def to_int(value):
    """KIS 숫자 문자열을 정수로 변환."""
    s = re.sub(r"[^0-9-]", "", str(value or ""))
    try:
        return int(s) if s not in ("", "-") else 0
    except ValueError:
        return 0


def get_token():
    """KIS 접근토큰 발급. 만료 전까지 프로세스 메모리에서 재사용."""
    global _ACCESS_TOKEN, _TOKEN_EXPIRES_AT

    if not APP_KEY or not APP_SECRET:
        raise RuntimeError(
            "KIS_APP_KEY와 KIS_APP_SECRET 환경변수를 먼저 설정하세요."
        )

    if _ACCESS_TOKEN and time.time() < _TOKEN_EXPIRES_AT - 60:
        return _ACCESS_TOKEN

    response = SESSION.post(
        TOKEN_URL,
        json={
            "grant_type": "client_credentials",
            "appkey": APP_KEY,
            "appsecret": APP_SECRET,
        },
        timeout=15,
    )
    response.raise_for_status()
    body = response.json()

    token = body.get("access_token")
    if not token:
        raise RuntimeError(f"KIS 토큰 발급 실패: {body}")

    _ACCESS_TOKEN = token
    expires_in = int(body.get("expires_in", 86400))
    _TOKEN_EXPIRES_AT = time.time() + expires_in
    return _ACCESS_TOKEN


def kis_get(url, tr_id, params, retry=True):
    """KIS 공통 GET 호출."""
    headers = {
        "authorization": f"Bearer {get_token()}",
        "appkey": APP_KEY,
        "appsecret": APP_SECRET,
        "tr_id": tr_id,
        "custtype": "P",
    }
    response = SESSION.get(
        url, headers=headers, params=params, timeout=20
    )

    # 토큰 오류 시 1회 재발급 후 재시도
    if response.status_code == 401 and retry:
        global _ACCESS_TOKEN
        _ACCESS_TOKEN = None
        return kis_get(url, tr_id, params, retry=False)

    response.raise_for_status()
    body = response.json()

    if body.get("rt_cd") != "0":
        raise RuntimeError(
            f"KIS API 오류 [{body.get('msg_cd')}]: {body.get('msg1')}"
        )
    return body


def daily(code, count=60):
    """국내주식 일봉 조회. KIS API 1회 최대 100건."""
    end_date = datetime.now().strftime("%Y%m%d")
    start_date = (datetime.now() - timedelta(days=count * 3)).strftime("%Y%m%d")

    body = kis_get(
        DAILY_URL,
        "FHKST03010100",
        {
            "FID_COND_MRKT_DIV_CODE": MARKET_DIV_CODE,
            "FID_INPUT_ISCD": code,
            "FID_INPUT_DATE_1": start_date,
            "FID_INPUT_DATE_2": end_date,
            "FID_PERIOD_DIV_CODE": "D",
            "FID_ORG_ADJ_PRC": "0",  # 수정주가
        },
    )

    rows = body.get("output2") or []
    result = []
    for row in rows:
        ymd = str(row.get("stck_bsop_date", ""))
        if len(ymd) != 8:
            continue
        result.append({
            "date": f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}",
            "o": to_int(row.get("stck_oprc")),
            "h": to_int(row.get("stck_hgpr")),
            "l": to_int(row.get("stck_lwpr")),
            "c": to_int(row.get("stck_clpr")),
        })

    result.sort(key=lambda x: x["date"])
    return result[-count:]


def _find_flow_record(body):
    """
    투자자 API의 output1/output2 중 투자자 수급 필드가 있는 행을 찾는다.
    API 응답의 배열/객체 차이에 대응한다.
    """
    candidate_rows = []

    for key in ("output1", "output2"):
        value = body.get(key)
        if isinstance(value, dict):
            candidate_rows.append(value)
        elif isinstance(value, list):
            candidate_rows.extend(x for x in value if isinstance(x, dict))

    flow_keys = (
        "frgn_ntby_tr_pbmn",
        "orgn_ntby_tr_pbmn",
        "prsn_ntby_tr_pbmn",
    )

    for row in candidate_rows:
        if any(k in row for k in flow_keys):
            return row

    return None


def flow_for_date(code, ymd):
    """
    지정일 종목별 투자자 매매동향.
    반환 금액 단위는 원이며, 최종 JSON에서는 억원 단위로 변환한다.
    """
    body = kis_get(
        FLOW_URL,
        "FHPTJ04160001",
        {
            "FID_COND_MRKT_DIV_CODE": MARKET_DIV_CODE,
            "FID_INPUT_ISCD": code,
            "FID_INPUT_DATE_1": ymd,
            "FID_ORG_ADJ_PRC": "",
            "FID_ETC_CLS_CODE": "",
        },
    )

    row = _find_flow_record(body)
    if not row:
        return None

    return {
        "date": ymd,
        "foreign": to_int(row.get("frgn_ntby_tr_pbmn")),
        "inst": to_int(row.get("orgn_ntby_tr_pbmn")),
        "indiv": to_int(row.get("prsn_ntby_tr_pbmn")),
        # KIS의 기금(연기금 등) 및 증권(금융투자) 순매수 거래대금
        "pension": to_int(row.get("fund_ntby_tr_pbmn")),
        "fin": to_int(row.get("scrt_ntby_tr_pbmn")),
    }


def flows(code, trading_dates):
    """최근 거래일별 수급을 조회해 기존 프런트엔드 형식으로 변환."""
    rows = []

    # 이 API는 기준일을 받으므로 최근 거래일마다 조회한다.
    for ymd in trading_dates:
        try:
            row = flow_for_date(code, ymd.replace("-", ""))
            if row:
                rows.append(row)
        except Exception as exc:
            print(f"[WARN] {code} {ymd} 수급 조회 실패: {exc}")
        time.sleep(0.12)

    rows.sort(key=lambda x: x["date"])
    dates = [r["date"][5:] for r in rows]

    def eok(key):
        return [round(r[key] / 100_000_000, 1) for r in rows]

    return dates, {
        "foreign": eok("foreign"),
        "inst": eok("inst"),
        "indiv": eok("indiv"),
        "pension": eok("pension"),
        "fin": eok("fin"),
    }


def streak(arr):
    """최근 연속 순매수 일수 및 3일 연속 신규 진입 여부."""
    s = 0
    for value in reversed(arr):
        if value > 0:
            s += 1
        else:
            break

    new_entry = (
        len(arr) >= 4
        and arr[-4] <= 0
        and arr[-3] > 0
        and arr[-2] > 0
        and arr[-1] > 0
    )
    return s, new_entry


def main():
    if not APP_KEY or not APP_SECRET:
        raise RuntimeError("KIS_APP_KEY / KIS_APP_SECRET 설정이 필요합니다.")

    out = []
    ok_flow = 0
    latest_dates = []

    for idx, (code, name, market) in enumerate(STOCKS, 1):
        try:
            candles = daily(code, count=60)
            if len(candles) < 2:
                print(f"[SKIP] {name}: 일봉 데이터 부족")
                continue

            last_dates = [x["date"] for x in candles[-5:]]
            dates, flow_data = flows(code, last_dates)

            if dates:
                ok_flow += 1

            # 일봉의 최신 거래일을 기준으로 수급 날짜를 맞춤
            latest_dates = dates or last_dates

            streaks, new_entries = {}, {}
            for key, values in flow_data.items():
                streaks[key], new_entries[key] = streak(values)

            current_close = candles[-1]["c"]
            previous_close = candles[-2]["c"]

            out.append({
                "code": code,
                "name": name,
                "market": market,
                "price": current_close,
                "prevClose": previous_close,
                "changeRate": round(
                    (current_close - previous_close) / previous_close * 100, 2
                ) if previous_close else 0.0,
                "dates": dates,
                "flows": flow_data,
                "streaks": streaks,
                "newEntries": new_entries,
                "daily": candles,
            })

            print(f"[OK] {idx}/{len(STOCKS)} {name}")
            time.sleep(0.15)

        except Exception as exc:
            print(f"[ERR] {name}({code}): {type(exc).__name__}: {exc}")

    output = {
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M KST"),
        "tradingDays": latest_dates,
        "count": len(out),
        "stocks": out,
    }

    Path("data.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        f"[DONE] 총 {len(out)}종목 저장 / "
        f"수급 데이터 조회 성공 종목: {ok_flow}"
    )


if __name__ == "__main__":
    main()
