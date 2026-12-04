
import subprocess
import sys

MARKETS = ["KOSPI", "KOSDAQ"]
TOTAL_SHARDS = 3


def main():
    for market in MARKETS:
        for shard in range(TOTAL_SHARDS):

            print(
                f"\n===== {market} "
                f"{shard + 1}/3 시작 =====",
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
                    f"[오류] {market} shard {shard}",
                    flush=True
                )

                raise RuntimeError(
                    "수집 작업 실패. 통합 작업을 중단합니다."
                )

    print("\n전체 수집 완료")


if __name__ == "__main__":
    main()
