국내 투자자 분석 및 실시간 주가 수집 프로젝트 히스토리

1. 프로젝트 개요

국내 주식시장의 투자자별 순매수 데이터를 분석하고, 종목별 주가 및 최근 가격 흐름을 한 화면에서 확인할 수 있는 웹사이트 구축 프로젝트.

주요 기능

- 외국인·기관·개인 투자자별 순매수 분석
- 3일 연속 순매수 종목 분석
- KOSPI / KOSDAQ 구분
- 투자자별 필터링
- 2개 이상 및 3개 투자자 동시 순매수 종목 검색
- 종목별 최근 1개월 주가 차트
- 실시간 주가 데이터 연동
- GitHub Actions 자동 데이터 수집
- 데이터 검증 및 백업

---

2. 데이터 파일 구성

현재 프로젝트에서 사용하는 주요 파일.

파일| 용도
data/ranking.json| 투자자별 순매수 랭킹 데이터
data/realtime_prices.json| 실시간 주가 수집 결과
data/realtime_prices_backup.json| 이전 실시간 주가 백업
data/realtime_price_failures.json| 주가 수집 실패 기록
realtime_validation_report.json| 데이터 검증 결과 보고서

실시간 주가 JSON 구조

"data/realtime_prices.json"

주요 필드:

- updated_at: 수집 데이터 생성 시각
- total: 전체 수집 대상 종목
- success: 수집 성공 종목
- failed: 수집 실패 종목
- success_rate: 성공률
- elapsed_seconds: 수집 소요 시간
- stocks: 종목별 주가 데이터

종목별 주요 항목:

- code: 종목코드
- name: 종목명
- price: 현재 수집 가격
- previous_close: 전일 종가
- change: 전일 대비 변동 금액
- change_rate: 등락률
- market_status: 시장 상태
- accumulated_volume: 누적 거래량
- polling_interval: 조회 간격
- fetched_at: 개별 종목 수집 시각

---

3. GitHub Actions 자동화

실시간 주가 수집 Workflow

파일:
".github/workflows/collect.yml"

기존 collect.yml을 삭제한 후 제공된 Workflow 설정으로 재구성하는 작업을 진행했다.

Workflow 이름

Realtime Price Collection

실행 방식

- 수동 실행: workflow_dispatch
- 자동 실행: 평일 한국 시간 오후 3시 35분
- Cron: "35 6 * * 1-5"
- 동시 요청 수: 3, 5, 6, 8 선택 가능
- 기본 동시 요청 수: 8
- 최대 동시 요청 수: 8

주요 실행 단계

1. GitHub 저장소 Checkout
2. Python 3.11 설치
3. requirements.txt 의존성 설치
4. ranking.json 파일 확인
5. 이전 실시간 주가 데이터 백업
6. realtime_price.py 실행
7. 수집 결과 검증
8. 실패 종목 확인
9. 결과 JSON 파일 GitHub 저장
10. 실행 결과 Artifact 업로드

수집 실행 결과

2026년 12월 7일 실행 결과:

항목| 결과
전체 종목| 997
수집 성공| 997
수집 실패| 0
저장 종목| 997
성공률| 100%
수집 소요 시간| 25.89초

GitHub Actions의 모든 단계가 초록색으로 완료되었다.

GitHub 저장소에 다음 파일이 생성 또는 갱신된 것을 확인했다.

- realtime_prices.json
- realtime_price_failures.json
- realtime_prices_backup.json

---

4. 데이터 검증 Workflow

검증 Workflow:
".github/workflows/validate-realtime.yml"

검증 실행 결과는 Artifact로 업로드되었다.

Artifact 이름:
"realtime-price-validation"

검증 보고서 결과:

{
  "result": "PASS",
  "summary": {
    "ranking_total": 997,
    "price_total": 997,
    "valid_rows": 997,
    "invalid_rows": 0,
    "duplicate_codes": 0,
    "missing_codes": 0,
    "extra_codes": 0,
    "failure_records": 0,
    "coverage_rate": 100.0
  }
}

검증 결과

- 랭킹 종목 수와 주가 종목 수 일치
- 잘못된 데이터 없음
- 중복 종목코드 없음
- 누락 종목 없음
- 추가 종목 없음
- 실패 기록 없음
- 데이터 커버리지 100%

검증 결과 PASS 확인 완료.

참고로 검증 보고서는 Artifact로 업로드되는 것과 GitHub 저장소에 파일로 저장되는 것은 별개다.

---

5. HTML 웹사이트 수정 작업

기존 HTML을 수정하여 실시간 주가 데이터 연결 기능을 추가했다.

기존 기능

- 종목 검색
- 외국인·기관·개인 선택
- 전체 종목 보기
- 2개 이상 순매수 종목
- 3개 모두 순매수 종목
- KOSPI / KOSDAQ 탭
- 투자자별 순매수 수량 및 금액
- 최근 1개월 미니 차트
- 네이버 증권 종목 상세 페이지 연결

추가한 실시간 주가 기능

1. "data/realtime_prices.json" 연결
2. 실시간 가격을 기존 종가보다 우선 표시
3. 전일 대비 상승·하락 금액 표시
4. 등락률 표시
5. 실시간 또는 기존 종가 구분
6. 주가 데이터 수집 시각 표시
7. 수동 새로고침 버튼
8. 60초 간격 자동 데이터 갱신
9. 실시간 데이터가 없을 때 기존 종가 표시

HTML 데이터 연결 경로

fetch(
    "./data/realtime_prices.json?t=" + Date.now(),
    { cache: "no-store" }
);

가격 적용 로직:

close: realtime?.price ?? stock.close,
change: realtime?.change ?? stock.change,
change_rate: realtime?.change_rate ?? stock.change_rate

---

6. 현재 확인된 문제

실시간 주가 표시가 아직 정상적으로 확인되지 않았다.

현재 웹사이트에서는 기존 주가가 표시되지만 실시간 주가로 표시되지 않는 문제가 남아 있다.

HTML 코드에는 실시간 가격 우선 적용 로직이 구현되어 있다.

따라서 다음 항목을 추가 확인해야 한다.

1. GitHub Pages에서 "data/realtime_prices.json"에 정상 접근하는지
2. 브라우저 Network에서 HTTP 200 응답이 발생하는지
3. JSON의 stocks 배열이 정상적으로 로드되는지
4. 실시간 주가 종목코드와 ranking.json 종목코드가 일치하는지
5. 브라우저 Console에 JavaScript 오류가 발생하는지
6. GitHub Pages에 최신 HTML이 실제 배포되었는지

현재 가장 중요한 점

GitHub Actions에서 주가 수집이 성공했다는 사실과 웹사이트에서 실시간 주가가 표시된다는 사실은 별개다.

또한 HTML의 60초 자동 새로고침은 이미 저장된 JSON 파일을 다시 읽는 기능이다.

60초마다 새로운 주가를 수집하는 기능은 아니다.

현재 Workflow의 자동 수집은 평일 오후 3시 35분에 한 번 실행되는 구조다.

---

7. 다음 작업 계획

1단계: 실시간 주가 연결 문제 해결

브라우저 F12 → Console에서 다음 코드 실행.

fetch("./data/realtime_prices.json?t=" + Date.now())
  .then(r => {
    console.log("HTTP:", r.status);
    return r.json();
  })
  .then(data => {
    console.log("수집 종목:", data.stocks.length);
    console.log("수집 시각:", data.updated_at);
    console.log("첫 번째 종목:", data.stocks[0]);
    console.log("실시간 가격:", data.stocks[0]?.price);
  })
  .catch(console.error);

결과를 확인하여 파일 접근 문제인지, 데이터 구조 문제인지, 종목코드 매칭 문제인지 구분한다.

2단계: 실시간 주가 표시 정상화

- 실시간 가격 적용 여부 확인
- 종목별 가격 매칭 확인
- 실시간 표시 상태 개선
- 데이터 수집 시각과 종목별 수집 시각 구분
- 데이터 연결 실패 시 명확한 오류 표시

3단계: 주가 자동 수집 주기 개선

현재 수집 Workflow는 평일 오후 3시 35분 실행이다.

장중 지속적인 가격 업데이트가 필요하다면 GitHub Actions 실행 주기를 별도로 설계해야 한다.

4단계: 최종 사이트 검증

- 997개 종목 가격 연결 확인
- 실시간 가격 표시 확인
- 상승·하락 색상 확인
- 투자자별 필터 정상 작동 확인
- 종목 검색 확인
- 모바일 화면 확인
- GitHub Pages 최신 배포 확인

---

8. 현재 프로젝트 진행 상태

작업| 상태
ranking.json 데이터 확보| 완료
실시간 주가 수집 Python| 완료
collect.yml 구성| 완료
최대 동시 요청 8개 설정| 완료
주가 997개 수집| 완료
수집 성공률 100%| 완료
이전 데이터 백업| 완료
실패 기록 파일 생성| 완료
검증 Workflow| 완료
데이터 검증 PASS| 완료
HTML 실시간 주가 연결 코드| 구현
웹사이트 실시간 가격 표시| 확인 필요
장중 자동 수집 주기 개선| 미완료

---

9. 다음 대화에서 이어서 진행할 작업

최우선 작업: 웹사이트에 실시간 주가가 표시되지 않는 문제 해결.

기존에 완성한 투자자 분석 기능과 데이터 수집 기능은 유지한다.

불필요하게 전체 프로젝트를 다시 만들지 않는다.

현재 HTML과 JSON 구조를 기준으로 문제를 찾아 수정한다.

최종 목표는 투자자별 순매수 분석과 실시간 주가가 하나의 웹사이트에서 정상적으로 작동하는 것이다.
