
import subprocess
import sys
import os
import json

MARKETS = ["KOSPI", "KOSDAQ"]
TOTAL_SHARDS = 3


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
        ],
        check=False
    )

    if result.returncode != 0:

        print(
            f"[실패] {market} shard {shard}",
            flush=True
        )

        return False

    output = (
        f"data/raw/{market.lower()}_{shard}.json"
    )

    if not os.path.exists(output):

        print(
            f"[실패] 결과 파일 없음: {output}",
            flush=True
        )

        return False

    try:

        with open(output, encoding="utf-8") as f:
            records = json.load(f)

        if not isinstance(records, list):
            raise ValueError("JSON 형식이 리스트가 아닙니다.")

        print(
            f"[성공] {output} | {len(records)}행",
            flush=True
        )

        return True

    except Exception as e:

        print(
            f"[실패] 결과 파일 검증 오류: {output} | {e}",
            flush=True
        )

        return False


def main():

    failed = []

    total_tasks = len(MARKETS) * TOTAL_SHARDS
    completed = 0

    print("========== 전체 수집 시작 ==========")

    for market in MARKETS:

        for shard in range(TOTAL_SHARDS):

            success = run_shard(market, shard)

            completed += 1

            print(
                f"\n전체 진행: {completed}/{total_tasks}",
                flush=True
            )

            if not success:
                failed.append((market, shard))

    print("\n========== 수집 결과 ==========")

    if failed:

        print("실패한 작업:")

        for market, shard in failed:

            print(
                f"- {market} shard {shard}"
            )

        raise RuntimeError(
            "일부 수집 작업이 실패했습니다."
        )

    print("전체 수집 완료")


if __name__ == "__main__":
    main()
