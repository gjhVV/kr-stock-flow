국내 주식 투자자 데이터 및 실시간 주가 수집 프로젝트 히스토리

- 프로젝트: Korean Stock Flow
- 최종 정리일: 2026-12-07
- 개발 환경: Python 3.11 / GitHub Actions
- 데이터 출처: 네이버 금융 API

---

1. 프로젝트 개요

국내 주식 종목의 투자자별 매매 데이터와 실시간 주가 데이터를 수집하고 분석하는 프로젝트.

주요 목표:

1. KOSPI 및 KOSDAQ 종목 데이터 수집
2. 투자자별 순매수 수량 및 금액 확보
3. 실시간 주가 수집
4. 기존 데이터와 신규 데이터 비교
5. 병합 데이터 관리
6. GitHub Actions를 이용한 자동 수집 및 저장

---

2. 기존 데이터 구조

주요 데이터 파일:

파일| 용도
ranking.json| 수집 대상 종목 목록
existing_entries.json| 기존 투자자 데이터
new_entries.json| 신규 투자자 데이터
merged.json| 통합 투자자 데이터
previous_ranking.json| 이전 순위 데이터
prices.json| 기존 주가 데이터
realtime_prices.json| 실시간 주가 데이터
realtime_price_failures.json| 실시간 주가 수집 실패 기록

원본 투자자 데이터는 다음과 같은 필드를 사용한다.

- date
- code
- name
- market
- investor
- net_quantity
- close
- change
- change_rate
- net_amount

실시간 주가 데이터는 별도 JSON으로 관리한다.

---

3. 투자자 데이터 검증 작업

3-1. validate_data.py 개발

기존 데이터와 신규 데이터를 비교하기 위해 검증 프로그램을 개발했다.

주요 기능:

- 기존 데이터 로드
- 신규 데이터 로드
- 종목코드 정규화
- 거래일 정규화
- 투자자별 데이터 인덱싱
- 중복 데이터 검사
- 순매수 수량 비교
- 순매수 금액 비교
- 병합 데이터 누락 검사
- JSON 검증 보고서 저장

3-2. 발생한 문제

기존 검증 프로그램은 다음 폴더 구조를 전제로 했다.

"data/raw_backup/"

"data/raw/"

그러나 실제 데이터는 다음 파일로 관리되고 있었다.

- existing_entries.json
- new_entries.json
- merged.json

이로 인해 파일 경로 및 데이터 구조가 일치하지 않는 문제가 발생했다.

실행 결과:

- 기존 데이터 118행
- 신규 데이터 318행
- 기존 유효 데이터 0행
- 신규 유효 데이터 0행
- 기존 형식 오류 118건
- 신규 형식 오류 318건
- 병합 데이터 40,110행

이 문제로 투자자 데이터 검증 작업은 중단했다.

3-3. 검증 작업의 교훈

향후 검증 프로그램을 다시 개발할 때는 다음을 우선해야 한다.

1. 실제 JSON 파일 구조 확인
2. 실제 필드명 확인
3. 투자자 이름 정규화
4. 기존 데이터와 신규 데이터의 구조 통일
5. 병합 데이터의 중복 및 누락 검사

검증이 완료되지 않은 데이터는 정상 데이터로 판정하지 않는다.

---

4. 실시간 주가 수집 작업

투자자 데이터 검증 작업을 잠시 중단하고 실시간 주가 수집 기능부터 안정화하기로 결정했다.

4-1. realtime_price.py 개발

네이버 실시간 주가 API를 사용한다.

API 주소:

"https://polling.finance.naver.com/api/realtime"

조회 방식:

"SERVICE_ITEM:{종목코드}"

수집 필드:

필드| 설명
code| 종목코드
name| 종목명
price| 현재가
previous_close| 전일 종가
change| 전일 대비
change_rate| 등락률
market_status| 시장 상태
accumulated_volume| 누적 거래량
polling_interval| API 폴링 간격
fetched_at| 수집 시간

4-2. 종목코드 자동 추출

"data/ranking.json"에서 종목코드를 자동으로 추출한다.

지원 필드:

- code
- stockCode
- itemCode
- item_code

중복 종목코드는 자동 제거한다.

종목 수를 997개로 고정하지 않고 ranking.json에 포함된 전체 종목을 대상으로 한다.

4-3. 병렬 수집 최적화

초기 수집 과정에서 배치 요청 및 누락 종목 재조회 방식의 속도 저하가 발생했다.

이후 종목별 병렬 요청 방식으로 개선했다.

최종 확인된 실행 결과:

항목| 결과
대상 종목| 997
동시 요청| 8
성공| 997
실패| 0
성공률| 100%
소요 시간| 26.45초
평균 속도| 37.7종목/초

위 결과는 실제 실행 로그를 기준으로 한다.

---

5. realtime_price.py 최종 개선 방향

현재 채택한 수집 코드의 주요 기능:

1. ranking.json 자동 분석
2. 전체 종목코드 추출
3. 중복 종목 제거
4. 최대 8개 스레드 병렬 수집
5. HTTP Session 재사용
6. 네이버 API 재시도
7. 실패 종목 개별 재조회
8. 기존 주가 데이터 백업
9. JSON 원자적 저장
10. 성공 및 실패 내역 분리 저장

실행 명령:

"python realtime_price.py --all"

동시 요청 수 지정:

"python realtime_price.py --all --workers 8"

동시 요청 수는 최대 8개로 제한한다.

생성 파일

파일| 설명
data/realtime_prices.json| 최신 실시간 주가
data/realtime_price_failures.json| 수집 실패 종목
data/realtime_prices_backup.json| 이전 실행 데이터 백업

주의: 실패 종목의 과거 가격을 이번 실행의 최신 가격으로 간주하지 않는다.

---

6. GitHub Actions 자동화

6-1. Workflow 파일

".github/workflows/realtime-price.yml"

6-2. 주요 기능

- 수동 실행 지원
- 평일 자동 실행
- Python 3.11 설정
- requirements.txt 설치
- ranking.json 존재 여부 확인
- 실시간 주가 수집
- 결과 파일 검증
- 실패 종목 확인
- Git 변경사항 자동 커밋
- 결과 아티팩트 업로드

6-3. 실행 일정

Cron:

"35 6 * * 1-5"

UTC 기준 평일 06:35

한국 시간 기준 평일 15:35.

6-4. 수동 실행 옵션

동시 요청 수:

- 3
- 5
- 6
- 8

기본값은 8이다.

6-5. GitHub 권한

저장소 설정에서 다음 권한이 필요하다.

Settings → Actions → General → Workflow permissions

Read and write permissions 활성화.

자동 커밋을 위해 필요한 설정이다.

---

7. 현재 프로젝트 상태

영역| 상태
ranking.json 종목코드 추출| 구현
실시간 주가 수집| 구현
8개 스레드 병렬 처리| 구현
실패 종목 재조회| 구현
JSON 백업| 구현
GitHub Actions 수동 실행| 구현
GitHub Actions 예약 실행| 설정
자동 커밋| 설정
투자자 데이터 검증| 보류
merged.json 검증| 보류

---

8. 향후 개발 순서

1단계: 실시간 주가 수집 안정화

- [ ] realtime_price.yml 실행 테스트
- [ ] 997개 이상 종목 수집 확인
- [ ] 실패 종목 발생 시 재조회 확인
- [ ] JSON 백업 정상 작동 확인
- [ ] GitHub 자동 커밋 확인

2단계: 실시간 주가 데이터 품질 개선

- [ ] 종목코드 누락 확인
- [ ] 현재가 0 또는 비정상 가격 검사
- [ ] 중복 종목 검사
- [ ] 시장 상태 확인
- [ ] 수집 시간 확인
- [ ] 장중 및 장 마감 데이터 구분

3단계: 투자자 데이터 검증 재개

- [ ] existing_entries.json 실제 구조 분석
- [ ] new_entries.json 실제 구조 분석
- [ ] merged.json 구조 분석
- [ ] 투자자 이름 정규화
- [ ] 중복 및 누락 검사
- [ ] 수량 및 금액 비교

4단계: 주가와 투자자 데이터 연결

- [ ] 종목코드 기준 연결
- [ ] 거래일 기준 연결
- [ ] 투자자별 순매수와 주가 변동 분석
- [ ] 투자자 수급 변화 분석
- [ ] 분석 결과 저장

5단계: 전체 자동화

- [ ] 데이터 수집 자동화
- [ ] 데이터 검증 자동화
- [ ] 주가 데이터 자동 업데이트
- [ ] 분석 데이터 자동 생성
- [ ] 오류 발생 시 별도 기록

---

9. 개발 시 반드시 지킬 원칙

1. 정상 작동하는 기존 수집 코드를 무리하게 변경하지 않는다.
2. 기존 데이터 파일을 임의로 삭제하지 않는다.
3. 신규 기능은 기존 기능과 분리해서 개발한다.
4. 데이터 구조를 먼저 확인한 후 검증 코드를 작성한다.
5. 종목 수를 특정 숫자로 고정하지 않는다.
6. API 실패와 실제 데이터 누락을 구분한다.
7. 실시간 주가와 과거 종가를 혼동하지 않는다.
8. 검증되지 않은 데이터는 PASS 처리하지 않는다.
9. GitHub Actions 실행 로그를 기준으로 정상 작동 여부를 판단한다.

---

10. 현재 작업 기준점

현재 프로젝트는 투자자 데이터 검증 작업을 잠시 중단하고 실시간 주가 수집 기능부터 다시 안정화하는 단계다.

현재 기준 파일

- "realtime_price.py"
- ".github/workflows/realtime-price.yml"
- "data/ranking.json"

현재 목표

ranking.json에 등록된 국내 주식 종목을 자동으로 추출하여 네이버 실시간 주가를 빠르고 안정적으로 수집하고, 결과를 GitHub 저장소에 자동 반영하는 것.

이 기능을 안정화한 다음 투자자 데이터 검증 및 merged.json 분석을 재개한다.
