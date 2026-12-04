
import json

from naver_client import get_investor_data

data = get_investor_data("005930")

print("전체 응답 키:")
print(list(data.keys()))

print("\n투자자 데이터:")

rows = data.get("dealTrendInfos", [])

print("데이터 개수:", len(rows))

if rows:
    print("\n첫 번째 데이터:")
    print(
        json.dumps(
            rows[0],
            ensure_ascii=False,
            indent=2
        )
    )
else:
    print("투자자 데이터가 비어 있습니다.")

