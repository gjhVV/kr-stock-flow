# kr-stock-flow 전체 시장 수급 수집기

## 파일
- `update_data.py`: KRX 종목목록 + 한국투자증권 종목별 일별 투자자 수급 수집
- `.github/workflows/daily_stock.yml`: 평일 자동 실행 및 수동 실행
- `requirements.txt`: Python 의존성

## GitHub Secrets
Repository → Settings → Secrets and variables → Actions → New repository secret

- `KIS_APP_KEY`
- `KIS_APP_SECRET`

키를 코드나 `config.py`에 직접 입력하지 마세요.

## 기존 저장소에 적용
1. 기존 `update_data.py`를 이 패키지의 파일로 교체
2. `.github/workflows/daily_stock.yml`을 교체
3. `requirements.txt` 추가(선택 사항, workflow는 직접 설치함)
4. `data.json`은 기존 파일을 백업한 뒤 실행
5. Actions에서 `Daily KRX Investor Flow Update` → Run workflow

## 중요한 데이터 범위/제한
- 종목 목록은 pykrx를 통해 KRX 상장 종목을 가져옵니다.
- 투자자 수급은 KIS `FHPTJ04160001` 종목별 일별 투자자매매동향을 사용합니다.
- API는 종목별 호출이 필요합니다. 최초 전체 종목 데이터 구축은 여러 번의 workflow 실행에 걸쳐 진행됩니다.
- `MAX_CALLS_PER_RUN`을 늘리면 실행시간과 호출 제한 위험도 함께 증가합니다.
- 본 코드는 `history.json`에 수집 결과를 누적하고 `progress.json`에 진행 위치를 저장합니다.
- 거래일 날짜는 실제 KIS 응답의 `stck_bsop_date`를 우선 사용합니다.
- KIS 응답 필드 구조나 계정별 호출 한도에 따라 조정이 필요할 수 있습니다. 첫 실행 로그를 확인하고 파싱 필드 및 호출 간격을 검증해야 합니다.
- 데이터가 없는 항목은 0으로 위장하지 않고 null로 출력합니다.

## 홈페이지 호환성
기존 `data.json`의 최상위 `updatedAt`, `tradingDays`, `count`, `stocks`와
종목별 `code`, `name`, `market`, `price`, `flows`, `streaks`, `newEntries`, `dates`
구조를 유지합니다. `dataStatus`, `validDays`, `meta` 필드가 추가됩니다.

주의: 기존 index.html이 `null`을 숫자처럼 표시하지 않도록 렌더링 부분에서
`value == null`일 때 `데이터 없음`으로 표시하는 처리가 필요합니다.
