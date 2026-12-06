
import subprocess
import sys
import os
import json
import time

from concurrent.futures import ThreadPoolExecutor, as_completed

MARKETS = ["KOSPI", "KOSDAQ"]
TOTAL_SHARDS = 9

# 초기 병렬 실행 수
MAX_WORKERS = 3

RAW_DIR = "data/raw"


def run_shard(market, shard):

    start_time = time.time()

    print(
        f"\n===== {market} {shard + 1}/{TOTAL_SHARDS} 시작 =====",
        flush=True
    )

    try:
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
            return market, shard, False

        output = os.path.join(
            RAW_DIR,
            f"{market.lower()}_{shard}.json"
        )

        if not os.path.exists(output):
            print(
                f"[실패] 결과 파일 없음: {output}",
                flush=True
            )
            return market, shard, False

        with open(output, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, list):
            raise ValueError(
                "JSON 형식이 리스트가 아닙니다."
            )

        elapsed = time.time() - start_time

        print(
            f"\n[성공] {output} "
            f"({len(data)}행, {elapsed:.1f}초)",
            flush=True
        )

        return market, shard, True

    except Exception as e:

        print(
            f"\n[오류] {market} shard {shard}: {e}",
            flush=True
        )

        return market, shard, False


def main():

    os.makedirs(RAW_DIR, exist_ok=True)

    start_time = time.time()

    failed = []
    succeeded = []

    tasks = [
        (market, shard)
        for market in MARKETS
        for shard in range(TOTAL_SHARDS)
    ]

    print("========== 투자자 데이터 수집 시작 ==========")
    print(f"전체 작업: {len(tasks)}개")
    print(f"동시 실행: {MAX_WORKERS}개")
    print("실행 방식: 병렬 수집")
    print("==============================================")

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

        futures = {
            executor.submit(
                run_shard,
                market,
                shard
            ): (market, shard)

            for market, shard in tasks
        }

        completed = 0

        for future in as_completed(futures):

            market, shard = futures[future]

            completed += 1

            try:
                result_market, result_shard, success = future.result()

                if success:
                    succeeded.append(
                        (result_market, result_shard)
                    )
                else:
                    failed.append(
                        (result_market, result_shard)
                    )

            except Exception as e:

                print(
                    f"[작업 예외] {market} shard {shard}: {e}",
                    flush=True
                )

                failed.append((market, shard))

            print(
                f"\n========== 진행 상황 "
                f"{completed}/{len(tasks)} "
                f"| 성공 {len(succeeded)} "
                f"| 실패 {len(failed)} ==========",
                flush=True
            )

    elapsed = time.time() - start_time

    print("\n========== 최종 수집 결과 ==========")

    print(f"전체 작업: {len(tasks)}")
    print(f"성공: {len(succeeded)}")
    print(f"실패: {len(failed)}")
    print(f"총 소요 시간: {elapsed:.1f}초")

    if failed:

        print("\n실패한 작업:")

        for market, shard in failed:
            print(
                f"- {market} shard {shard}"
            )

        raise RuntimeError(
            "일부 수집 작업이 실패했습니다."
        )

    print("\n전체 18개 작업 완료")


if __name__ == "__main__":
    main()
