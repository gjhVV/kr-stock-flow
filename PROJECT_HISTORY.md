국내 투자자 연속 순매수 분석 프로젝트

프로젝트 진행 히스토리 및 복구 노트

- 프로젝트명: 국내 투자자 분석 및 주가 수집
- 개발 언어: Python 3.11
- 데이터 출처: 네이버 증권
- 분석 대상: KOSPI / KOSDAQ
- 대시보드: Streamlit
- 자동 실행: GitHub Actions

---

1. 프로젝트 목표

국내 주식시장에서 투자자별 연속 순매수 종목을 분석하고 랭킹으로 제공하는 시스템 구축.

주요 기능:

1. KOSPI / KOSDAQ 전체 종목 수집
2. 네이버 증권 투자자별 순매수 데이터 수집
3. 외국인, 기관, 개인 및 세부 투자자 분석
4. 연속 순매수 일수 계산
5. 3일 순매수 금액 기준 랭킹 생성
6. 신규 및 기존 편입 구분
7. 최근 1개월 주가 데이터 수집
8. 종목별 주가 차트 데이터 연결
9. Streamlit 웹 대시보드 제공
10. GitHub Actions 자동 데이터 업데이트

---

2. 현재 프로젝트 파일 구조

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
│   │   ├── kosdaq_0.json
│   │   ├── ...
│   │   └── kosdaq_8.json
│   │
│   ├── merged.json
│   ├── ranking.json
│   ├── prices.json
│   └── price_failures.json
│
├── collector_shard.py
├── merge_data.py
├── analyzer.py
├── analyze_market.py
├── naver_client.py
├── collect_price_history.py
├── app.py
├── clean_json.py
└── requirements.txt

---

3. 사용 라이브러리

streamlit
pandas
requests
plotly
finance-datareader
beautifulsoup4

---

4. 각 파일의 역할

collector_shard.py

- FinanceDataReader로 KOSPI / KOSDAQ 종목 목록 조회
- 시장별 9개 구간으로 분할
- 네이버 증권 투자자 데이터를 종목별 수집
- 수집 결과를 data/raw에 저장
- 23분 실행 제한 적용

naver_client.py

- 네이버 증권 API 연결
- 투자자 순매수 데이터 조회
- 최근 1개월 주가 데이터 조회
- API 재시도 및 오류 처리

merge_data.py

- KOSPI / KOSDAQ 원본 데이터 통합
- 중복 데이터 제거
- 날짜 및 종목 기준 정렬
- merged.json 저장

analyzer.py

- 투자자별 순매수 데이터 정규화
- 연속 순매수 일수 계산
- 3일 순매수 수량 및 금액 계산
- 시장별, 투자자별 랭킹 계산
- 이전 랭킹 비교 기능

analyze_market.py

- merged.json 로드
- 투자자별 분석 실행
- 신규 및 기존 편입 구분
- 이전 랭킹 비교
- 주가 차트 데이터 연결
- ranking.json 저장

collect_price_history.py

- ranking.json에서 종목 추출
- 최근 1개월 주가 수집
- prices.json 저장
- 기존 데이터 보존
- 수집 실패 내역 저장
- ranking.json에 price_history 연결

app.py

- Streamlit 대시보드
- 시장별 필터
- 투자자별 필터
- 신규 / 기존 편입 필터
- 종목 검색
- 순매수 TOP 20 차트
- 종목 상세 테이블

clean_json.py

- JSON 저장 전 데이터 정리 기능

---

5. 가장 중요한 분석 기준

연속 순매수 계산

주말과 공휴일은 별도로 계산하지 않는다.

실제 거래 데이터에 존재하는 날짜의 순매수 여부만 확인한다.

- 순매수 수량이 양수이면 연속 순매수
- 순매수 수량이 0 이하이면 연속 기록 종료
- 최근 거래일부터 역순으로 계산
- 연속 3일 이상인 종목만 분석 대상

신규 / 기존 편입 기준

연속 순매수 일수| 편입 구분
3일| 신규
4일 이상| 기존
3일 미만| 랭킹 제외

주말이나 공휴일을 고려한 날짜 차이 계산은 사용하지 않는다.

랭킹 기준

- 최근 연속 순매수 구간 중 가장 최근 3거래일
- 3일 순매수 수량 합계
- 3일 순매수 금액 합계
- 순매수 금액 내림차순 정렬
- 시장 및 투자자별 개별 순위 산정

순매수 금액 계산:

순매수 수량 × 종가

---

6. 주가 데이터 기준

- 네이버 증권 일별 주가 API 사용
- 최근 45일 범위에서 거래일 데이터 수집
- 최근 약 1개월 차트 제공
- 최소 2거래일 이상 확보
- 가격 데이터가 없으면 기존 데이터 보존
- ranking.json에 price_history 연결

주가 저장 파일:

data/prices.json
data/price_failures.json

---

7. GitHub Actions 자동화

현재 workflow는 다음 순서로 실행한다.

1. 저장소 체크아웃
2. Python 3.11 설치
3. requirements.txt 라이브러리 설치
4. analyze_market.py 실행
5. collect_price_history.py 실행
6. data 폴더 GitHub 저장소에 반영

현재 실행 방식은 workflow_dispatch 수동 실행이다.

---

8. 현재까지 구현된 기능

- [x] KOSPI / KOSDAQ 종목 수집
- [x] 9개 구간 분할 수집
- [x] 네이버 투자자 데이터 조회
- [x] 데이터 병합
- [x] 중복 제거
- [x] 투자자별 순매수 분석
- [x] 연속 순매수 일수 계산
- [x] 3일 순매수 금액 계산
- [x] 투자자별 랭킹 계산
- [x] 이전 랭킹 비교
- [x] 신규 / 기존 편입 구분 기준 확정
- [x] 월간 주가 수집 코드
- [x] 주가 데이터 저장 및 기존 데이터 보존
- [x] Streamlit 대시보드 기본 코드
- [x] GitHub Actions 기본 workflow

---

9. 반드시 기억해야 할 수정 사항

신규 / 기존 판정

이전에는 거래일 간 날짜 차이를 이용하여 연속 순매수를 계산하려는 방식이 있었으나 사용하지 않는다.

실제 데이터 행 기준으로 연속 순매수를 계산한다.

is_new_entry = consecutive_days == 3

is_existing = consecutive_days > 3

3일이면 신규, 4일 이상이면 기존이다.

이전 랭킹 비교

이전 랭킹에 존재하는지 여부와 신규 / 기존 편입 판정은 별개다.

신규 / 기존 판정은 오직 현재 연속 순매수 일수로 결정한다.

---

10. 다음 진행 예정 작업

1순위: 분석 로직 최종 검증

- analyzer.py 전체 코드 검토
- analyze_market.py 전체 코드 검토
- 신규 / 기존 판정 일관성 확인
- 거래일 기준 연속 순매수 검증
- 순매수 금액 및 랭킹 검증

2순위: Streamlit 대시보드 개선

- 종목 선택 기능
- 종목별 최근 1개월 주가 차트
- 외국인 / 기관 / 개인 순매수 추이
- 연속 순매수 일수 표시
- 이전 순위 대비 상승 / 하락 표시
- 신규 편입 종목 강조
- 시장별 TOP 20 제공

3순위: 데이터 신뢰성 개선

- 네이버 API 응답 오류 관리
- 누락 종목 재수집
- 주가 데이터 검증
- 기존 데이터 보존
- 수집 성공률 표시

4순위: GitHub Actions 자동화

- 정기 실행 스케줄 추가
- 데이터 업데이트 자동화
- 실패 시 재실행 방안 마련
- GitHub 저장소 데이터 관리

---

11. 다음 대화에서 이어서 진행할 내용

이 프로젝트는 기존 코드를 유지하면서 단계적으로 개선한다.

기존 파일을 임의로 삭제하거나 구조를 크게 변경하지 않는다.

특히 다음 기준을 유지한다.

1. 신규는 연속 순매수 정확히 3일
2. 기존은 연속 순매수 4일 이상
3. 주말과 공휴일은 계산에서 제외
4. 실제 거래 데이터 행 기준으로 연속 일수 계산
5. 최근 3거래일 순매수 금액으로 랭킹
6. KOSPI / KOSDAQ 구분 유지
7. 외국인 / 기관 / 개인 구분 유지
8. 기존 주가 데이터 보존
9. ranking.json과 prices.json 연결 유지

다음 작업 시작점:

analyzer.py와 analyze_market.py의 최종 로직을 검증하고 Streamlit 대시보드에 종목별 주가 차트와 투자자별 순매수 분석을 추가한다.
