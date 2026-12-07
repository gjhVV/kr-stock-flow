
import json
from pathlib import Path

path = Path("data/merged.json")

with open(path, "r", encoding="utf-8") as f:
    data = json.load(f)

print("데이터 타입:", type(data).__name__)

if isinstance(data, list):
    print("전체 레코드:", len(data))

    for item in data[:3]:
        print(json.dumps(item, ensure_ascii=False, indent=2))

elif isinstance(data, dict):
    print("최상위 키:", list(data.keys()))

    for key, value in data.items():
        print("\n키:", key)

        if isinstance(value, list):
            print("레코드 수:", len(value))
            print(json.dumps(value[:2], ensure_ascii=False, indent=2))

