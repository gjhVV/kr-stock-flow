
import subprocess
import sys
import os
import json

MARKETS = ["KOSPI", "KOSDAQ"]
TOTAL_SHARDS = 9

RAW_DIR = "data/raw"


def run_shard(market, shard):

    print(
        f"\n===== {market} {shard + 1}/{TOTAL_SHARDS} 시작 =====",
        flush=True
    )

    result = subprocess.run(
        [
            sys.executable,
            "collector_shard.py",
            market,
            str(shard)
        ]
    )

    if result.returncode != 0:
        print(
            f"[실패] {market} shard {shard}",
            flush=True
        )
        return False

    output = os.path.join(
        RAW_DIR,
        f"{market.lower()}_{shard}.json"
    )

    if not os.path.exists(output):
        print(f"[실패] 결과 파일 없음: {output}")
        return False

    try:
        with open(output, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, list):
            raise ValueError("JSON 형식이 리스트가 아닙니다.")

    except Exception as e:
        print(f"[실패] 파일 검증 오류: {output} - {e}")
        return False

    print(
        f"[성공] {output} ({len(data)}행)",
        flush=True
    )

    return True


def main():

    os.makedirs(RAW_DIR, exist_ok=True)

    failed = []

    for market in MARKETS:

        for shard in range(TOTAL_SHARDS):

            success = run_shard(
                market,
                shard
            )

            if not success:
                failed.append((market, shard))

    print("\n========== 수집 결과 ==========")

    if failed:

        print("실패한 작업:")

        for market, shard in failed:
            print(f"- {market} shard {shard}")

        raise RuntimeError(
            "일부 수집 작업이 실패했습니다."
        )

    print("전체 18개 작업 완료")


if __name__ == "__main__":
    main()
