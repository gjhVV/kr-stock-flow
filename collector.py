
import subprocess
import sys
import os

MARKETS = ["KOSPI", "KOSDAQ"]
TOTAL_SHARDS = 9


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

    output = (
        f"data/raw/{market.lower()}_{shard}.json"
    )

    if not os.path.exists(output):

        print(
            f"[실패] 결과 파일 없음: {output}",
            flush=True
        )

        return False

    print(
        f"[성공] {output}",
        flush=True
    )

    return True


def main():

    failed = []

    total = len(MARKETS) * TOTAL_SHARDS
    completed = 0

    for market in MARKETS:

        for shard in range(TOTAL_SHARDS):

            success = run_shard(
                market,
                shard
            )

            completed += 1

            if not success:
                failed.append((market, shard))

            print(
                f"\n전체 진행: {completed}/{total}",
                flush=True
            )

    print("\n========== 수집 결과 ==========")

    print(f"전체 작업: {total}")
    print(f"성공: {total - len(failed)}")
    print(f"실패: {len(failed)}")

    if failed:

        print("\n실패한 작업:")

        for market, shard in failed:

            print(
                f"- {market} shard {shard}"
            )

        raise RuntimeError(
            "일부 수집 작업이 실패했습니다."
        )

    print("\n전체 수집 완료")


if __name__ == "__main__":
    main()
