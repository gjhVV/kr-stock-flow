국내 주식 투자자 데이터 수집 및 검증 진행 상황

1. 프로젝트 목적

네이버 금융 데이터를 기반으로 국내 주식 투자자별 순매수 데이터를 수집하고, 기존 데이터와 신규 데이터의 정확성을 검증한다.

주요 목표:

- KOSPI / KOSDAQ 투자자 데이터 수집
- 종목별 투자자 순매수 수량 및 금액 저장
- 기존 데이터와 신규 데이터 비교
- merged.json 병합 데이터 검증
- 데이터 누락, 중복, 불일치 확인
- GitHub Actions 자동화

---

2. 주요 데이터 파일

파일| 용도
data/existing_entries.json| 기존 투자자 데이터
data/new_entries.json| 신규 투자자 데이터
data/merged.json| 기존 및 신규 병합 데이터
data/ranking.json| 종목 순위 데이터
data/realtime_prices.json| 실시간 주가 데이터
data/realtime_price_failures.json| 실시간 주가 수집 실패 기록
data/validation/validation_report.json| 데이터 검증 보고서
data/verification/| 투자자 데이터 정확성 검증 결과

기존에 확인된 데이터 규모

- existing_entries.json: 118행
- new_entries.json: 318행
- merged.json: 40,110행

---

3. 실시간 주가 수집 작업

파일

"realtime_price.py"

수집 기준

- ranking.json에서 종목코드 자동 추출
- 매일 달라지는 종목 수 자동 반영
- 종목별 실시간 주가 조회
- ThreadPoolExecutor 병렬 처리
- 실패 종목 별도 저장
- 결과 JSON 자동 생성

최근 실행 결과

항목| 결과
전체 종목| 997
성공| 997
실패| 0
성공률| 100%
소요 시간| 26.45초
평균 속도| 37.7종목/초
동시 요청| 8

결과 파일:

- data/realtime_prices.json
- data/realtime_price_failures.json

---

4. 투자자 데이터 정확성 검증

파일

"validate_investor_data.py"

주요 기능:

- 기존 원본 데이터 로드
- 종목별 네이버 API 재조회
- 투자자별 순매수 수량 비교
- 종가 비교
- 순매수 금액 비교
- 순매수 금액 산식 검증
- 누락 및 불일치 검출
- CSV 및 JSON 결과 저장

실행 예시:

python validate_investor_data.py --limit 30

전체 검증:

python validate_investor_data.py --all

결과 저장 위치:

"data/verification/"

---

5. 병합 데이터 검증

파일

"validate_merged.py"

목적:

- merged.json 데이터 구조 확인
- 기존 및 신규 데이터 병합 결과 검증
- 누락 레코드 확인
- 중복 레코드 확인
- 종목·투자자·거래일 기준 검증

---

6. 통합 데이터 검증

파일

"validate_data.py"

현재 실행 인자:

python validate_data.py \
  --old-file data/existing_entries.json \
  --new-file data/new_entries.json \
  --merged-file data/merged.json

검증 항목:

1. 기존 데이터 읽기
2. 신규 데이터 읽기
3. 데이터 정규화
4. 기존 및 신규 데이터 비교
5. 병합 데이터 누락 검사
6. 중복 검사
7. 수량 및 금액 불일치 검사
8. 검증 보고서 저장

---

7. GitHub Actions

주요 Workflow

파일| 기능
realtime-price-test.yml| 실시간 주가 수집 테스트
check-merged.yml| 투자자 데이터 통합 검증
verify-investor.yml| 투자자 데이터 정확성 검증
collect.yml| 데이터 수집
market_analysis.yml| 시장 분석
stock.yml| 주식 데이터 처리

check-merged.yml

현재 JSON 구조 진단 단계를 추가했다.

진단 대상:

- data/existing_entries.json
- data/new_entries.json
- data/merged.json

진단 결과:

"data/validation/json_structure_report.json"

GitHub Actions Artifact:

"investor-validation-report"

---

8. 현재 발생한 문제

최근 Investor Data Validation 실행 결과:

기존 데이터: 118행
신규 데이터: 318행

기존 유효 데이터: 0행
신규 유효 데이터: 0행

공통 데이터: 0
기존 누락: 0
신규 추가: 0
수량·금액 불일치: 0

병합 데이터: 40,110행
병합 누락: 0행

기존 형식 오류: 118
신규 형식 오류: 318

검증 결과: CHECK_REQUIRED

문제 분석

기존 데이터와 신규 데이터가 모두 형식 오류로 처리되고 있다.

436건 모두 유효 데이터로 인식되지 않는 상황이다.

가능성이 있는 원인:

1. JSON 최상위 구조가 예상과 다름
2. 데이터가 중첩된 객체 안에 저장됨
3. 필드명이 검증기에서 사용하는 이름과 다름
4. 날짜 또는 종목코드 형식이 다름
5. 투자자 데이터 구조가 파일마다 다름

현재 병합 데이터 40,110행은 읽혔지만, 원본 데이터의 정상 여부는 아직 확인되지 않았다.

---

9. 다음 진행 작업

1단계: JSON 구조 진단

GitHub Actions에서 다음 작업을 실행한다.

1. Actions 접속
2. Investor Data Validation 선택
3. 최근 실행 선택
4. Debug JSON structure 단계 확인

다음 세 파일의 실제 구조를 확인한다.

- existing_entries.json
- new_entries.json
- merged.json

2단계: validate_data.py 수정

실제 JSON 구조를 확인한 뒤 전체 코드를 수정한다.

필수 기능:

- 배열 및 중첩 JSON 자동 인식
- 필드명 자동 매핑
- 종목코드 정규화
- 투자자명 정규화
- 날짜 정규화
- 수량 및 금액 비교
- 기존 데이터 누락 검사
- 신규 데이터 추가 검사
- 병합 데이터 누락 및 중복 검사
- 상세 CSV 보고서 생성
- JSON 검증 보고서 생성

3단계: 검증 재실행

기존 데이터와 신규 데이터가 정상적으로 인식되는지 확인한다.

436건의 형식 오류가 해결되었는지 확인한 후 전체 데이터 검증을 진행한다.

4단계: 자동화 안정화

최종적으로 GitHub Actions에서 다음 작업을 자동화한다.

- 데이터 수집
- 실시간 주가 수집
- 기존 및 신규 데이터 병합
- 데이터 무결성 검사
- 투자자 데이터 정확성 검증
- 검증 결과 Artifact 저장

---

10. 현재 작업 상태

작업| 상태
실시간 주가 수집| 완료
997종목 주가 수집| 성공
투자자 데이터 수집| 진행 중
merged.json 생성| 완료
merged.json 검증| 추가 확인 필요
JSON 구조 진단| 실행 결과 확인 필요
validate_data.py 수정| 대기
전체 데이터 무결성 검증| 대기

다음 대화에서 이어서 진행할 내용

가장 먼저 existing_entries.json과 new_entries.json의 실제 JSON 구조를 확인한다.

그 결과를 바탕으로 validate_data.py를 전체 수정하고, 436건의 형식 오류를 해결한다.

최종 목표는 40,110행의 merged.json을 포함한 전체 투자자 데이터의 무결성을 검증하는 것이다.
