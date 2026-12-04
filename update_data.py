"""
KIS Open API 국내주식 데이터 수집기 (수급 API 호출 최적화 버전)

핵심 변경:
1) 일별 수급 API를 종목당 5회 호출하던 방식을 종목당 1회 호출로 변경
2) KIS 공식 예제와 동일하게 investor-trade-by-stock-daily / FHPTJ04160001 사용
3) output1 + output2를 모두 읽어 날짜별 데이터 병합
4) HTTP 500/일시 오류 재시도(최대 3회, 지수형 대기)
5) 수급 조회 실패를 0원으로 정상 데이터처럼 숨기지 않고 flowStatus에 기록

GitHub Actions Secrets:
  KIS_APP_KEY
  KIS_APP_SECRET

필요 패키지:
  requests
"""

import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

APP_KEY = os.getenv("KIS_APP_KEY", "").strip()
APP_SECRET = os.getenv("KIS_APP_SECRET", "").strip()
BASE_URL = os.getenv(
    "KIS_BASE_URL", "https://openapi.koreainvestment.com:9443"
).rstrip("/")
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
SESSION.headers.update({"User-Agent": "kr-stock-flow/3.0"})
_ACCESS_TOKEN = None
_TOKEN_EXPIRES_AT = 0


def to_int(value):
    s = re.sub(r"[^0-9-]", "", str(value or ""))
    try:
        return int(s) if s not in ("", "-") else 0
    except ValueError:
        return 0


def get_token():
    global _ACCESS_TOKEN, _TOKEN_EXPIRES_AT
    if not APP_KEY or not APP_SECRET:
        raise RuntimeError("KIS_APP_KEY / KIS_APP_SECRET GitHub Secrets 설정을 확인하세요.")

    if _ACCESS_TOKEN and time.time() < _TOKEN_EXPIRES_AT - 60:
        return _ACCESS_TOKEN

    response = SESSION.post(
        TOKEN_URL,
        json={
            "grant_type": "client_credentials",
            "appkey": APP_KEY,
            "appsecret": APP_SECRET,
        },
        timeout=20,
    )
    response.raise_for_status()
    body = response.json()
    token = body.get("access_token")
    if not token:
        raise RuntimeError(f"KIS 토큰 발급 실패: {body}")

    _ACCESS_TOKEN = token
    _TOKEN_EXPIRES_AT = time.time() + int(body.get("expires_in", 86400))
    return token


def kis_get(url, tr_id, params, retries=3):
    global _ACCESS_TOKEN
    last_error = None

    for attempt in range(retries):
        headers = {
            "authorization": f"Bearer {get_token()}",
            "appkey": APP_KEY,
            "appsecret": APP_SECRET,
            "tr_id": tr_id,
            "custtype": "P",
        }
        try:
            response = SESSION.get(
                url, headers=headers, params=params, timeout=25
            )

            if response.status_code == 401 and attempt < retries - 1:
                _ACCESS_TOKEN = None
                time.sleep(1)
                continue

            if response.status_code >= 500:
                body_preview = response.text[:500]
                raise RuntimeError(
                    f"HTTP {response.status_code} KIS 서버 오류: {body_preview}"
                )

            response.raise_for_status()
            body = response.json()

            if body.get("rt_cd") != "0":
                raise RuntimeError(
                    f"KIS API 오류 [{body.get('msg_cd')}]: {body.get('msg1')}"
                )
            return body

        except Exception as exc:
            last_error = exc
            if attempt < retries - 1:
                wait = 2 ** attempt
                print(f"[RETRY] {tr_id} {attempt + 1}/{retries}회 실패: {exc}; {wait}초 후 재시도")
                time.sleep(wait)

    raise RuntimeError(str(last_error))


def daily(code, count=60):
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
            "FID_ORG_ADJ_PRC": "0",
        },
    )

    result = []
    for row in body.get("output2") or []:
        ymd = str(row.get("stck_bsop_date", ""))
        if len(ymd) != 8 or not ymd.isdigit():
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


def as_rows(value):
    if isinstance(value, list):
        return [x for x in value if isinstance(x, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def investor_rows(code, base_date):
    """
    KIS 공식 예제의 종목별 투자자매매동향(일별).
    기준일 1회 조회로 output1/output2의 과거 거래일 목록을 수신한다.
    """
    body = kis_get(
        FLOW_URL,
        "FHPTJ04160001",
        {
            "FID_COND_MRKT_DIV_CODE": MARKET_DIV_CODE,
            "FID_INPUT_ISCD": code,
            "FID_INPUT_DATE_1": base_date.replace("-", ""),
            "FID_ORG_ADJ_PRC": "",
            "FID_ETC_CLS_CODE": "",
        },
    )

    # output1과 output2에 분리된 필드가 있을 수 있으므로 날짜 기준 병합
    merged = {}
    for output_name in ("output1", "output2"):
        for row in as_rows(body.get(output_name)):
            ymd = str(row.get("stck_bsop_date") or row.get("bsop_date") or "")
            if len(ymd) == 8 and ymd.isdigit():
                merged.setdefault(ymd, {}).update(row)

    # 일부 응답 형식의 단일 output도 수용
    if not merged:
        for row in as_rows(body.get("output")):
            ymd = str(row.get("stck_bsop_date") or row.get("bsop_date") or "")
            if len(ymd) == 8 and ymd.isdigit():
                merged.setdefault(ymd, {}).update(row)

    if not merged:
        keys = {
            name: list(body.get(name, [{}])[0].keys())
            if isinstance(body.get(name), list) and body.get(name)
            else list(body.get(name, {}).keys()) if isinstance(body.get(name), dict)
            else []
            for name in ("output1", "output2", "output")
        }
        raise RuntimeError(f"수급 응답에 날짜별 행이 없습니다. 응답 필드: {keys}")

    return merged


def flows(code, trading_dates):
    if not trading_dates:
        return [], {}, "일봉 거래일 없음"

    # 최근 거래일 기준으로 수급 API를 종목당 1회만 호출
    base_date = trading_dates[-1]
    records = investor_rows(code, base_date)

    dates = []
    values = {
        "foreign": [],
        "inst": [],
        "indiv": [],
        "pension": [],
        "fin": [],
    }

    field_map = {
        "foreign": "frgn_ntby_tr_pbmn",
        "inst": "orgn_ntby_tr_pbmn",
        "indiv": "prsn_ntby_tr_pbmn",
        "pension": "fund_ntby_tr_pbmn",
        "fin": "scrt_ntby_tr_pbmn",
    }

    missing_fields = []
    for key, field in field_map.items():
        if not any(field in row for row in records.values()):
            missing_fields.append(field)

    for date_text in trading_dates:
        ymd = date_text.replace("-", "")
        row = records.get(ymd)

        if row is None:
            # 데이터가 없는 날을 0 순매수로 위장하지 않도록 null 저장
            dates.append(date_text[5:])
            for key in values:
                values[key].append(None)
            continue

        dates.append(date_text[5:])
        for key, field in field_map.items():
            if field not in row:
                values[key].append(None)
            else:
                values[key].append(round(to_int(row[field]) / 100_000_000, 1))

    if missing_fields:
        status = "일부 수급 필드 누락: " + ", ".join(missing_fields)
    elif all(all(v is None for v in arr) for arr in values.values()):
        status = "최근 거래일 수급 데이터 없음"
    else:
        status = "ok"

    return dates, values, status


def streak(arr):
    valid = [v for v in arr if v is not None]
    count = 0
    for value in reversed(arr):
        if value is None:
            break
        if value > 0:
            count += 1
        else:
            break

    new_entry = (
        len(arr) >= 4
        and arr[-4] is not None and arr[-4] <= 0
        and arr[-3] is not None and arr[-3] > 0
        and arr[-2] is not None and arr[-2] > 0
        and arr[-1] is not None and arr[-1] > 0
    )
    return count, new_entry


def main():
    if not APP_KEY or not APP_SECRET:
        raise RuntimeError("KIS_APP_KEY / KIS_APP_SECRET 설정이 필요합니다.")

    out = []
    ok_flow = 0
    flow_errors = 0
    latest_dates = []

    for idx, (code, name, market) in enumerate(STOCKS, 1):
        try:
            candles = daily(code, count=60)
            if len(candles) < 2:
                print(f"[SKIP] {name}: 일봉 데이터 부족")
                continue

            last_dates = [x["date"] for x in candles[-5:]]
            try:
                dates, flow_data, flow_status = flows(code, last_dates)
                if flow_status == "ok":
                    ok_flow += 1
                else:
                    flow_errors += 1
                    print(f"[WARN] {code} {name} 수급 상태: {flow_status}")
            except Exception as exc:
                dates = last_dates
                flow_data = {
                    "foreign": [None] * len(last_dates),
                    "inst": [None] * len(last_dates),
                    "indiv": [None] * len(last_dates),
                    "pension": [None] * len(last_dates),
                    "fin": [None] * len(last_dates),
                }
                flow_status = f"조회 실패: {exc}"
                flow_errors += 1
                print(f"[WARN] {code} {name} 수급 조회 실패: {exc}")

            latest_dates = dates or last_dates

            streaks = {}
            new_entries = {}
            for key, arr in flow_data.items():
                streaks[key], new_entries[key] = streak(arr)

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
                "flowStatus": flow_status,
                "daily": candles,
            })

            print(f"[OK] {idx}/{len(STOCKS)} {name} | 수급={flow_status}")
            time.sleep(0.25)

        except Exception as exc:
            print(f"[ERR] {name}({code}): {type(exc).__name__}: {exc}")

    output = {
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M KST"),
        "tradingDays": latest_dates,
        "count": len(out),
        "flowSuccessCount": ok_flow,
        "flowErrorCount": flow_errors,
        "stocks": out,
    }

    Path("data.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        f"[DONE] 종목 {len(out)}개 저장 | "
        f"수급 정상 {ok_flow}개 | 수급 오류/누락 {flow_errors}개"
    )

    # 수급이 전부 실패한 경우 Actions도 실패 처리해 조용히 잘못된 데이터를 배포하지 않음
    if out and ok_flow == 0:
        raise RuntimeError(
            "모든 종목의 수급 데이터 조회에 실패했습니다. "
            "위 [WARN] 로그와 KIS API 응답을 확인하세요."
        )


if __name__ == "__main__":
    main()
