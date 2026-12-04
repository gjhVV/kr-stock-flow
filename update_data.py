# -*- coding: utf-8 -*-
"""
KRX 전체 종목 투자자 수급 수집기
- 종목 목록: pykrx(KRX 상장 종목 목록)
- 수급: 한국투자증권 공식 Open API
- 일별 누적 저장: history.json
- 홈페이지 호환 데이터: data.json

필수 GitHub Secrets:
  KIS_APP_KEY
  KIS_APP_SECRET

주의:
  전체 상장 종목의 종목별 수급은 종목마다 API를 호출해야 합니다.
  최초 전체 과거 데이터 구축은 호출량이 많으므로 MAX_CALLS_PER_RUN 단위로
  나누어 진행합니다. 데이터가 확인되지 않은 값은 0으로 위장하지 않고 null로 둡니다.
"""
import os
import sys
import json
import time
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from pykrx import stock

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data.json"
HISTORY_FILE = ROOT / "history.json"
PROGRESS_FILE = ROOT / "progress.json"

BASE_URL = os.getenv("KIS_BASE_URL", "https://openapi.koreainvestment.com:9443")
APP_KEY = os.getenv("KIS_APP_KEY", "").strip()
APP_SECRET = os.getenv("KIS_APP_SECRET", "").strip()
MAX_CALLS = int(os.getenv("MAX_CALLS_PER_RUN", "250"))
CALL_INTERVAL = float(os.getenv("KIS_CALL_INTERVAL", "0.35"))
MAX_RETRIES = int(os.getenv("KIS_MAX_RETRIES", "5"))
MARKET_DIV = "J"  # KRX
TR_ID = "FHPTJ04160001"
LOG = logging.getLogger("krx-flow")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "kr-stock-flow/2.0"})


def read_json(path: Path, default: Any) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        LOG.warning("%s 읽기 실패: %s", path.name, exc)
    return default


def write_json_atomic(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def require_secrets() -> None:
    if not APP_KEY or not APP_SECRET:
        raise RuntimeError("GitHub Secrets KIS_APP_KEY / KIS_APP_SECRET 설정이 필요합니다.")


def get_token(force: bool = False) -> str:
    cache = read_json(ROOT / ".kis_token_cache.json", {})
    now = time.time()
    if not force and cache.get("access_token") and cache.get("expires_at", 0) > now + 60:
        return cache["access_token"]

    url = f"{BASE_URL}/oauth2/tokenP"
    response = SESSION.post(
        url,
        json={"grant_type": "client_credentials", "appkey": APP_KEY, "appsecret": APP_SECRET},
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()
    token = payload.get("access_token")
    if not token:
        raise RuntimeError(f"토큰 발급 실패: {payload}")
    expires = int(payload.get("expires_in", 86400))
    write_json_atomic(ROOT / ".kis_token_cache.json",
                      {"access_token": token, "expires_at": now + expires})
    return token


def kis_get(path: str, tr_id: str, params: Dict[str, str]) -> Dict[str, Any]:
    url = f"{BASE_URL}{path}"
    for attempt in range(MAX_RETRIES):
        token = get_token()
        headers = {
            "authorization": f"Bearer {token}",
            "appkey": APP_KEY,
            "appsecret": APP_SECRET,
            "tr_id": tr_id,
            "custtype": "P",
        }
        try:
            response = SESSION.get(url, headers=headers, params=params, timeout=25)
            if response.status_code == 401:
                get_token(force=True)
                raise requests.HTTPError("401 token refresh", response=response)
            if response.status_code == 429 or response.status_code >= 500:
                wait = min(90, (2 ** attempt) * 2)
                LOG.warning("HTTP %s, %s초 대기 후 재시도", response.status_code, wait)
                time.sleep(wait)
                continue
            response.raise_for_status()
            body = response.json()
            rt_cd = str(body.get("rt_cd", "0"))
            msg_cd = str(body.get("msg_cd", ""))
            if rt_cd != "0":
                msg = str(body.get("msg1", "KIS API 오류"))
                if msg_cd == "EGW00201" or "초당 거래건수" in msg:
                    wait = min(65, 2 + attempt * 12)
                    LOG.warning("호출 제한 %s: %s초 대기", msg_cd, wait)
                    time.sleep(wait)
                    continue
                raise RuntimeError(f"KIS {msg_cd}: {msg}")
            time.sleep(CALL_INTERVAL)
            return body
        except (requests.RequestException, ValueError) as exc:
            wait = min(60, 2 ** (attempt + 1))
            LOG.warning("요청 실패 %d/%d: %s; %s초 후 재시도",
                        attempt + 1, MAX_RETRIES, exc, wait)
            time.sleep(wait)
    raise RuntimeError("KIS API 재시도 횟수 초과")


def market_tickers() -> List[Dict[str, str]]:
    # KRX가 제공하는 당일 기준 상장 종목 목록. 주말/휴일에는 직전 영업일을 사용.
    date = datetime.now().strftime("%Y%m%d")
    for _ in range(10):
        try:
            rows = []
            for market, label in (("KOSPI", "KOSPI"), ("KOSDAQ", "KOSDAQ")):
                for code in stock.get_market_ticker_list(date=date, market=market):
                    name = stock.get_market_ticker_name(code)
                    if code and name:
                        rows.append({"code": str(code).zfill(6), "name": name, "market": label})
            if rows:
                return rows
        except Exception as exc:
            LOG.warning("KRX 종목목록 조회 실패(%s): %s", date, exc)
        date = (datetime.strptime(date, "%Y%m%d") - timedelta(days=1)).strftime("%Y%m%d")
    raise RuntimeError("KRX 전체 종목 목록을 가져오지 못했습니다.")


def num(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def first_record(value: Any) -> Dict[str, Any]:
    if isinstance(value, list):
        return value[0] if value else {}
    return value if isinstance(value, dict) else {}


def parse_investor_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """KIS 공식 샘플의 output1/output2 응답을 모두 살펴 투자자 수급 필드를 추출."""
    candidates = []
    for key in ("output1", "output2"):
        value = payload.get(key)
        if isinstance(value, list):
            candidates.extend(x for x in value if isinstance(x, dict))
        elif isinstance(value, dict):
            candidates.append(value)

    # 공식 샘플 필드명: frgn_ntby_qty, prsn_ntby_qty, orgn_ntby_qty 등
    record = next((r for r in candidates if any(
        k in r for k in ("frgn_ntby_qty", "orgn_ntby_qty", "frgn_ntby_tr_pbmn")
    )), {})
    if not record:
        return {}

    return {
        "date": record.get("stck_bsop_date") or record.get("bsop_date"),
        "foreignQty": num(record.get("frgn_ntby_qty")),
        "instQty": num(record.get("orgn_ntby_qty")),
        "individualQty": num(record.get("prsn_ntby_qty")),
        "pensionQty": num(record.get("fund_ntby_qty")),
        "financialInvestmentQty": num(record.get("scrt_ntby_qty")),
        "foreign": num(record.get("frgn_ntby_tr_pbmn")),
        "inst": num(record.get("orgn_ntby_tr_pbmn")),
        "indiv": num(record.get("prsn_ntby_tr_pbmn")),
        "pension": num(record.get("fund_ntby_tr_pbmn")),
        "fin": num(record.get("scrt_ntby_tr_pbmn")),
        "close": num(record.get("stck_clpr") or record.get("stck_prpr")),
    }


def fetch_stock_flow(code: str, date_yyyymmdd: str) -> Dict[str, Any]:
    payload = kis_get(
        "/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily",
        TR_ID,
        {
            "FID_COND_MRKT_DIV_CODE": MARKET_DIV,
            "FID_INPUT_ISCD": code,
            "FID_INPUT_DATE_1": date_yyyymmdd,
            "FID_ORG_ADJ_PRC": "",
            "FID_ETC_CLS_CODE": "",
        },
    )
    parsed = parse_investor_payload(payload)
    if not parsed:
        raise RuntimeError(f"{code} 응답에 투자자 수급 필드가 없습니다.")
    return parsed


def recent_weekdays(count: int = 5) -> List[str]:
    # 거래일 확정은 KRX 종목목록의 성공 날짜와 결합하며, 휴장일은 API 무응답으로 판정.
    days = []
    cursor = datetime.now().date()
    while len(days) < count and len(days) < 14:
        if cursor.weekday() < 5:
            days.append(cursor.strftime("%Y%m%d"))
        cursor -= timedelta(days=1)
    return days


def build_output(universe: List[Dict[str, str]], history: Dict[str, Any],
                 updated_at: str, status: Dict[str, Any]) -> Dict[str, Any]:
    stocks_out = []
    trading_days = sorted({d for item in history.values() for d in item.get("days", {})})[-5:]
    for item in universe:
        code = item["code"]
        h = history.get(code, {})
        days = h.get("days", {})
        rows = [days[d] for d in trading_days if d in days]
        # data.json의 flows 단위는 억원. KIS 금액은 원 단위로 반환.
        def series(key: str) -> List[Optional[float]]:
            return [round(v / 1e8, 1) if isinstance(v, (int, float)) else None
                    for v in (row.get(key) for row in rows)]
        foreign, inst, indiv = series("foreign"), series("inst"), series("indiv")
        pension, fin = series("pension"), series("fin")
        close = next((row.get("close") for row in reversed(rows) if row.get("close") is not None), None)
        def streak(arr):
            count = 0
            for v in reversed(arr):
                if v is not None and v > 0:
                    count += 1
                else:
                    break
            new = len(arr) >= 4 and arr[-4] is not None and arr[-4] <= 0 and all(
                x is not None and x > 0 for x in arr[-3:])
            return count, new
        flow_map = {"foreign": foreign, "inst": inst, "indiv": indiv,
                    "pension": pension, "fin": fin}
        streaks, new_entries = {}, {}
        for key, values in flow_map.items():
            streaks[key], new_entries[key] = streak(values)
        valid = len(rows) == 5 and all(x is not None for x in foreign + inst + indiv)
        stocks_out.append({
            **item,
            "price": close,
            "prevClose": None,
            "changeRate": None,
            "dates": [d[4:6] + "-" + d[6:8] for d in trading_days if d in days],
            "flows": flow_map,
            "streaks": streaks,
            "newEntries": new_entries,
            "daily": [],
            "dataStatus": "complete" if valid else ("partial" if rows else "missing"),
            "validDays": len(rows),
        })
    # 구버전 홈페이지의 stocks 배열과 count 필드를 유지
    return {
        "updatedAt": updated_at,
        "tradingDays": [d[4:6] + "-" + d[6:8] for d in trading_days],
        "count": len(stocks_out),
        "stocks": stocks_out,
        "meta": {
            "provider": "KIS Open API",
            "universe": "KOSPI+KOSDAQ",
            "status": status,
            "note": "수급 미확인 값은 null이며 0으로 대체하지 않습니다.",
        },
    }


def main() -> None:
    require_secrets()
    universe = market_tickers()
    LOG.info("KOSPI+KOSDAQ 종목 %d개 확인", len(universe))

    history = read_json(HISTORY_FILE, {})
    progress = read_json(PROGRESS_FILE, {"date": None, "index": 0})
    today = datetime.now().strftime("%Y%m%d")
    # 한 번에 최신 영업일 하루를 처리하고, API 호출량 한도 내에서 이어서 진행
    target_date = today
    cursor = int(progress.get("index", 0)) if progress.get("date") == target_date else 0
    processed = 0
    success = 0
    failed = 0

    for item in universe[cursor:]:
        if processed >= MAX_CALLS:
            break
        code = item["code"]
        try:
            row = fetch_stock_flow(code, target_date)
            row["date"] = row.get("date") or target_date
            # API가 다른 날짜를 반환하면 실제 반환 날짜를 키로 저장
            actual_date = str(row["date"]).replace("-", "")
            entry = history.setdefault(code, {"name": item["name"], "market": item["market"], "days": {}})
            entry["name"], entry["market"] = item["name"], item["market"]
            entry["days"][actual_date] = row
            # 최근 10거래일만 보존
            for old in sorted(entry["days"])[:-10]:
                del entry["days"][old]
            success += 1
            LOG.info("[OK] %s %s", code, item["name"])
        except Exception as exc:
            failed += 1
            LOG.warning("[WARN] %s %s: %s", code, item["name"], exc)
        processed += 1

        # 중간 저장: GitHub Actions 중단 시에도 진행상황 보존
        if processed % 25 == 0:
            write_json_atomic(HISTORY_FILE, history)
            write_json_atomic(PROGRESS_FILE, {"date": target_date, "index": cursor + processed})
            write_json_atomic(DATA_FILE, build_output(universe, history,
                datetime.now().strftime("%Y-%m-%d %H:%M KST"),
                {"processed": processed, "success": success, "failed": failed,
                 "cursor": cursor + processed, "total": len(universe)}))

    write_json_atomic(HISTORY_FILE, history)
    next_index = cursor + processed
    complete = next_index >= len(universe)
    write_json_atomic(PROGRESS_FILE, {
        "date": target_date,
        "index": 0 if complete else next_index,
        "completed": complete,
    })
    output = build_output(universe, history, datetime.now().strftime("%Y-%m-%d %H:%M KST"),
        {"processed": processed, "success": success, "failed": failed,
         "cursor": next_index, "total": len(universe), "complete": complete})
    write_json_atomic(DATA_FILE, output)
    LOG.info("완료: 이번 실행 %d개 처리, 성공 %d, 실패 %d, 전체 %d, 진행 %d/%d",
             processed, success, failed, len(universe), next_index, len(universe))


if __name__ == "__main__":
    main()
