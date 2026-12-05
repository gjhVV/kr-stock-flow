국내 투자자 연속 순매수 랭킹 프로젝트 히스토리

- 최종 정리일: 2026-12-06
- 프로젝트: 국내 주식 투자자별 연속 순매수 분석 시스템
- 대상 시장: KOSPI / KOSDAQ
- 실행 환경: Python 3.11 / GitHub Actions / Streamlit

---

1. 프로젝트 목적

네이버 증권 데이터를 기반으로 국내 주식시장의 투자자별 순매수 흐름을 수집하고 분석한다.

주요 분석 대상:

- 외국인
- 기관
- 개인
- 금융투자
- 투신
- 연기금

핵심 기능:

1. KOSPI / KOSDAQ 전체 종목 데이터 수집
2. 투자자별 순매수 데이터 정규화
3. 연속 순매수 일수 분석
4. 순매수 금액 기준 랭킹 생성
5. 신규 / 기존 편입 구분
6. 이전 순위 비교
7. 최근 1개월 주가 데이터 수집
8. 종목별 주가 차트 연결
9. Streamlit 대시보드 제공
10. GitHub Actions 자동 업데이트

---

2. 신규 / 기존 편입 판정 기준

현재 프로젝트에서 가장 중요한 기준이다.

주말 및 공휴일을 별도로 계산하지 않는다.

실제 데이터에 존재하는 순매수 기록을 기준으로 연속 순매수 일수를 계산한다.

연속 순매수 일수| 구분
정확히 3일| 신규
4일 이상| 기존
3일 미만| 랭킹 제외

Python 판정 코드:

is_new_entry = days == 3

주의:

- 주말을 고려한 달력 날짜 계산을 신규 판정에 사용하지 않는다.
- 공휴일을 별도로 보정하지 않는다.
- 3일을 초과하면 무조건 기존으로 표시한다.

---

3. 현재 프로젝트 파일 구조

project/
│
├── .github/
│   └── workflows/
│       └── update.yml
│
├── data/
│   ├── raw/
│   │   ├── kospi_0.json
│   │   ├── kospi_1.json
│   │   ├── ...
│   │   ├── kospi_8.json
│   │   ├── kosdaq_0.json
│   │   ├── ...
│   │   └── kosdaq_8.json
│   │
│   ├── merged.json
│   ├── ranking.json
│   ├── previous_ranking.json
│   ├── prices.json
│   └── price_failures.json
│
├── collector.py
├── collector_shard.py
├── merge_data.py
├── analyzer.py
├── analyze_market.py
├── collect_price_history.py
├── naver_client.py
│
├── app.py
├── requirements.txt
│
└── PROJECT_HISTORY.md

참고:

- 실제 파일 구성은 저장소에서 확인해야 한다.
- "new_entries.json", "existing_entries.json"은 현재 워크플로에서 검증 대상으로 지정되어 있지만 생성 코드가 확인되지 않았으므로 추가 확인이 필요하다.
- "merged.json"은 분석에 필요한 중간 데이터이므로 현재 파이프라인에서는 삭제하지 않는다.

---

4. 파일별 역할

collector.py

KOSPI / KOSDAQ 데이터 수집 실행 관리.

설정:

- 시장: KOSPI, KOSDAQ
- TOTAL_SHARDS = 9
- 총 18개 수집 작업

각 작업은 "collector_shard.py"를 실행한다.

결과:

- "data/raw/kospi_0.json" ~ "kospi_8.json"
- "data/raw/kosdaq_0.json" ~ "kosdaq_8.json"

수집 실패 및 결과 파일 검증 기능 포함.

collector_shard.py

개별 시장 및 분할 단위의 원본 데이터 수집.

merge_data.py

18개 원본 파일을 통합한다.

기능:

- 데이터 검증
- 종목코드 6자리 정규화
- 날짜 정규화
- 숫자 데이터 검증
- 중복 제거
- 정렬
- JSON 저장 및 검증

결과:
"data/merged.json"

analyzer.py

투자자별 연속 순매수 분석 모듈.

주요 기능:

- 투자자별 순매수 데이터 정규화
- 날짜 정렬
- 중복 데이터 제거
- 연속 순매수 일수 계산
- 최근 3일 순매수 수량 합산
- 최근 3일 순매수 금액 합산
- 순매수 금액 기준 순위 산출
- 이전 랭킹 비교 기능

중요한 판정:

is_new_entry = consecutive_days == 3

analyze_market.py

전체 분석 실행 파일.

실행 순서:

1. merged.json 읽기
2. 이전 ranking.json 읽기
3. analyzer.py 분석 실행
4. 이전 순위 비교
5. 신규 / 기존 판정
6. prices.json 주가 데이터 연결
7. JSON 데이터 정리
8. ranking.json 저장
9. 저장 결과 검증

결과:
"data/ranking.json"

collect_price_history.py

랭킹에 포함된 종목의 최근 1개월 주가 수집.

주요 기능:

- ranking.json에서 고유 종목 추출
- 네이버 주가 데이터 요청
- 기존 주가 데이터 보존
- 요청 실패 내역 기록
- 가격 데이터 정규화
- ranking.json 차트 데이터 연결

결과:

- "data/prices.json"
- "data/price_failures.json"
- 업데이트된 "data/ranking.json"

주의:

- 가격 데이터가 수집되지 않아도 기존 데이터는 보존하도록 설계되어 있다.
- "prices.json"의 저장 구조는 "stocks" 딕셔너리 형태다.

app.py

Streamlit 대시보드.

주요 기능:

- 시장 선택
- 투자자 선택
- 신규 / 기존 필터
- 종목명 및 종목코드 검색
- 전체 종목 수 요약
- 신규 / 기존 종목 수 요약
- 누적 순매수 금액 표시
- TOP 20 순매수 차트
- 종목별 순위 테이블
- 이전 순위 변화 표시
- 종목별 상세 분석
- 최근 주가 차트
- 데이터 업데이트 시간 표시

requirements.txt

현재 확인된 패키지:

streamlit
pandas
numpy
requests
plotly
finance-datareader
beautifulsoup4

---

5. ranking.json 주요 데이터 구조

종목별 기본 데이터:

{
  "market": "KOSPI",
  "investor": "외국인",
  "code": "005930",
  "name": "삼성전자",
  "days": 3,
  "is_new_entry": true,
  "rank": 1,
  "previous_rank": null,
  "close": 100000,
  "change": 1000,
  "change_rate": 1.01,
  "net_quantity": 100000,
  "net_amount": 10000000000,
  "dates": [
    "2026-12-02",
    "2026-12-03",
    "2026-12-04"
  ],
  "price_history": [
    {
      "date": "2026-11-10",
      "close": 98000
    }
  ]
}

위 데이터는 구조 설명용 예시이며 실제 수집값이 아니다.

---

6. prices.json 주요 구조

{
  "updated_at": "2026-12-06T09:00:00+09:00",
  "stocks": {
    "KOSPI_005930": {
      "market": "KOSPI",
      "code": "005930",
      "name": "삼성전자",
      "close": 100000,
      "prices": [
        {
          "date": "2026-12-01",
          "close": 99000
        }
      ]
    }
  },
  "summary": {
    "requested": 1,
    "success": 1,
    "failures": 0,
    "preserved": 0,
    "total_saved": 1
  }
}

---

7. GitHub Actions 자동화

파일:
".github/workflows/update.yml"

현재 설정:

- 수동 실행: workflow_dispatch
- 자동 실행: 평일 오전 8시 30분 UTC
- Python 3.11
- 전체 데이터 수집
- 이전 랭킹 백업
- 데이터 병합
- 투자자 순매수 분석
- 최근 1개월 주가 수집
- JSON 검증
- GitHub 자동 커밋 및 푸시

현재 워크플로 실행 순서:

Checkout
   ↓
Python 설치
   ↓
requirements 설치
   ↓
이전 ranking.json 백업
   ↓
collector.py
   ↓
merge_data.py
   ↓
analyze_market.py
   ↓
collect_price_history.py
   ↓
ranking.json 검증
   ↓
prices.json 검증
   ↓
신규 / 기존 JSON 검증
   ↓
GitHub Commit & Push

주의:

- 현재 워크플로는 "new_entries.json", "existing_entries.json"을 검증한다.
- 실제 생성 코드가 확인되지 않았으므로 Actions 실행 전 이 부분을 점검해야 한다.
- cron은 UTC 기준이므로 한국 시간과 9시간 차이가 있다.

---

8. 현재까지 확인한 주요 설계 사항

1. 신규 편입은 정확히 3일이다.
2. 4일 이상은 기존 편입이다.
3. 주말 및 공휴일 별도 계산은 하지 않는다.
4. 순매수 금액은 수량 × 종가의 합산 추정치다.
5. 이전 순위는 이전 ranking.json을 기준으로 비교한다.
6. 가격 데이터는 별도 prices.json에 보관한다.
7. ranking.json에는 가격 차트 데이터를 연결한다.
8. KOSPI와 KOSDAQ은 별도로 구분한다.
9. 종목코드는 항상 6자리로 정규화한다.
10. JSON 저장 시 NaN 및 Infinity를 허용하지 않는다.

---

9. 다음 진행 작업

현재까지 주요 Python 코드와 Streamlit 화면 코드를 확인했다.

다음 작업은 실제 전체 파이프라인 검증이다.

1단계: 파일 간 호환성 확인

- collector.py
- collector_shard.py
- merge_data.py
- analyzer.py
- analyze_market.py
- collect_price_history.py
- naver_client.py
- app.py

2단계: GitHub Actions 수정

- 생성되지 않는 JSON 검증 단계 정리
- 이전 랭킹 백업과 비교 로직 확인
- 실행 순서 확인
- 실패 시 기존 데이터 보호 확인

3단계: 실제 GitHub Actions 테스트

- workflow_dispatch 실행
- 18개 수집 작업 확인
- merged.json 생성 확인
- ranking.json 생성 확인
- 신규 / 기존 판정 확인
- prices.json 생성 확인
- 차트 데이터 연결 확인

4단계: Streamlit 배포

- Streamlit Cloud 연결
- GitHub 저장소 연결
- app.py 실행
- 대시보드 확인

5단계: 최종 안정화

- API 오류 대응
- 중복 데이터 점검
- 데이터 누락 점검
- 가격 데이터 보존 점검
- 자동 업데이트 확인

---

10. 다음 대화에서 이어서 사용할 지시문

아래 문장을 다음 대화에 붙여 넣으면 된다.

"국내 투자자 연속 순매수 랭킹 프로젝트를 이어서 진행하자. PROJECT_HISTORY.md 내용을 기준으로 작업하고, 신규는 정확히 연속 3일, 기존은 4일 이상이라는 기준을 유지해줘. 현재 파일 간 호환성과 GitHub Actions update.yml을 먼저 점검하고 전체 파이프라인을 완성하자. 기존 기능을 임의로 삭제하지 말고 수정할 파일은 전체 코드로 제공해줘."

---

현재 진행 위치: GitHub Actions 및 전체 파이프라인 최종 점검 단계

기본 분석 구조와 Streamlit 화면 구성은 확인했으며, 실제 자동 실행 및 배포 검증은 아직 완료되지 않았다.
