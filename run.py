#!/usr/bin/env python3
"""
MoMi Batch Runner — parallel account farming with proxy support.

Usage:
    python3 run.py                          # interactive mode
    python3 run.py 10                       # 10 accounts, defaults
    python3 run.py 10 --workers 4           # 10 accounts, 4 parallel workers
    python3 run.py 10 --proxy http://user:pass@host:port
    python3 run.py 10 --headless            # no browser window
    python3 run.py 10 --proxy http://... --workers 4 --headless
"""

import argparse
import math
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).parent
FARM_SCRIPT = ROOT / "farm.py"

# Default proxy configs
PROXIES = {
    "dataimpulse": "http://997616a254f42231d6bc:2b18a1af1ffcf881@gw.dataimpulse.com:823",
    "webshare": "http://hpeigrcr-1:ajim54op2rq6@p.webshare.io:80",
}


def run_batch(start: int, end: int, worker_id: int, proxy: str, headless: bool) -> dict:
    """Run a batch of accounts in one browser session."""
    count = end - start + 1
    cmd = [sys.executable, str(FARM_SCRIPT), str(count)]
    if headless:
        cmd.append("--headless")
    if proxy:
        cmd.extend(["--proxy", proxy])

    env = os.environ.copy()
    # Remove proxy env vars — farm.py handles proxy directly
    for k in ["HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY"]:
        env.pop(k, None)

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, env=env,
            timeout=count * 120,  # 2 min per account max
            cwd=str(ROOT),
        )
        return {
            "worker": worker_id,
            "range": f"{start}-{end}",
            "count": count,
            "success": result.returncode == 0,
            "output": result.stdout[-1500:],
            "error": result.stderr[-500:] if result.stderr else "",
        }
    except subprocess.TimeoutExpired:
        return {
            "worker": worker_id,
            "range": f"{start}-{end}",
            "count": count,
            "success": False,
            "output": "",
            "error": "Timeout exceeded",
        }
    except Exception as e:
        return {
            "worker": worker_id,
            "range": f"{start}-{end}",
            "count": count,
            "success": False,
            "output": "",
            "error": str(e),
        }


def count_existing_accounts() -> int:
    """Count accounts already created."""
    accounts_file = ROOT / "accounts.txt"
    if accounts_file.exists():
        return len(accounts_file.read_text().strip().splitlines())
    return 0


def main():
    parser = argparse.ArgumentParser(description="MoMi Batch Runner")
    parser.add_argument("count", nargs="?", type=int, help="Number of accounts to create")
    parser.add_argument("--workers", "-w", type=int, default=1, help="Parallel workers (default: 1)")
    parser.add_argument("--proxy", "-p", type=str, default="", help="Proxy URL or preset name (dataimpulse/webshare)")
    parser.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    args = parser.parse_args()

    # Resolve proxy
    proxy = args.proxy
    if proxy in PROXIES:
        proxy = PROXIES[proxy]

    # Interactive count if not provided
    count = args.count
    if count is None:
        try:
            raw = input("Berapa akun? [default 1]: ").strip()
            count = int(raw) if raw else 1
        except (EOFError, ValueError):
            count = 1

    workers = min(args.workers, count)

    # Stats
    before = count_existing_accounts()
    print(f"\n{'='*50}")
    print(f"MoMi Batch Runner")
    print(f"{'='*50}")
    print(f"Accounts to create : {count}")
    print(f"Workers            : {workers}")
    print(f"Headless           : {args.headless}")
    print(f"Proxy              : {'enabled (' + proxy.split('@')[-1] + ')' if proxy else 'disabled'}")
    print(f"Existing accounts  : {before}")
    print(f"{'='*50}\n")

    # Split work
    batch_size = math.ceil(count / workers)
    batches = []
    for i in range(workers):
        start = i * batch_size + 1
        end = min((i + 1) * batch_size, count)
        if start <= count:
            batches.append((start, end, i + 1))

    print(f"Batch分配:")
    for s, e, w in batches:
        print(f"  Worker {w}: accounts {s}-{e} ({e-s+1} accounts)")
    print()

    # Run
    start_time = time.time()
    results = []

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(run_batch, s, e, w, proxy, args.headless): w
            for s, e, w in batches
        }

        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            status = "OK" if result["success"] else "FAIL"
            print(f"[Worker {result['worker']}] {status} ({result['range']})")
            if result["output"]:
                # Print last few lines of output
                lines = result["output"].strip().splitlines()
                for line in lines[-3:]:
                    print(f"  {line}")
            if result["error"]:
                print(f"  ERROR: {result['error'][:200]}")
            print()

    # Summary
    elapsed = time.time() - start_time
    after = count_existing_accounts()
    created = after - before

    print(f"\n{'='*50}")
    print(f"Results")
    print(f"{'='*50}")
    print(f"Time elapsed    : {elapsed:.0f}s ({elapsed/60:.1f} min)")
    print(f"Accounts before : {before}")
    print(f"Accounts after  : {after}")
    print(f"Created         : {created}")
    print(f"Success rate    : {created}/{count} ({created/count*100:.1f}%)" if count > 0 else "")
    print(f"{'='*50}")

    # Show recent accounts
    if after > 0:
        accounts_file = ROOT / "accounts.txt"
        lines = accounts_file.read_text().strip().splitlines()
        print(f"\nLast 5 accounts:")
        for line in lines[-5:]:
            parts = line.split("\t")
            if len(parts) >= 3:
                print(f"  {parts[0]} | key: {parts[2][:14]}...")


if __name__ == "__main__":
    main()
