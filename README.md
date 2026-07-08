# MoMi — Xiaomi MiMo Account Farmer

Automated Xiaomi MiMo Platform account registration with Playwright + Buster captcha solver.

## Features

- reCAPTCHA bypass via Buster extension (no API key needed)
- Disposable email via T-Mail (mail.zyvenox.my.id)
- Proxy support (DataImpulse, Webshare, any HTTP proxy)
- Multi-worker parallel mode for high-core servers
- Auto API key creation

---

## Quick Start (Jupyter Notebook)

### Step 1: Clone

```python
!git clone https://github.com/miasus-agentic/momi.git
%momi
```

### Step 2: Install Dependencies

```python
import subprocess, os

subprocess.run(["pip", "install", "playwright", "playwright-stealth"], check=True)
os.system("playwright install chromium")
os.system("apt-get install -y libglib2.0-0 libnss3 libnspr4 libdbus-1-3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2")
print("Done!")
```

### Step 3: Configure

```python
import os

# How many accounts to create
COUNT = 10

# Headless mode (no browser window)
HEADLESS = True

# Proxy (leave empty to skip)
# DataImpulse rotating
PROXY_URL = "http://997616a254f42231d6bc:2b18a1af1ffcf881@gw.dataimpulse.com:823"

# Or Webshare backbone
# PROXY_URL = "http://hpeigrcr-1:ajim54op2rq6@p.webshare.io:80"

# Or no proxy
# PROXY_URL = ""

# Workers (parallel browser instances)
# 160 vCPU server: 4-8 workers
# Small server: 1-2 workers
WORKERS = 4

print(f"Count: {COUNT}")
print(f"Headless: {HEADLESS}")
print(f"Proxy: {'enabled' if PROXY_URL else 'disabled'}")
print(f"Workers: {WORKERS}")
```

### Step 4: Run Single (Test)

```python
# Test single account first
cmd = "python3 farm.py 1"
if HEADLESS:
    cmd += " --headless"
if PROXY_URL:
    os.environ["HTTP_PROXY"] = PROXY_URL
    os.environ["HTTPS_PROXY"] = PROXY_URL

print(f"Running: {cmd}")
os.system(cmd)
```

### Step 5: Run Batch with Workers

```python
import subprocess, time, math
from concurrent.futures import ThreadPoolExecutor, as_completed

def run_batch(start, end, worker_id):
    """Run a batch of accounts in one browser session."""
    count = end - start + 1
    cmd = ["python3", "farm.py", str(count)]
    if HEADLESS:
        cmd.append("--headless")

    env = os.environ.copy()
    if PROXY_URL:
        env["HTTP_PROXY"] = PROXY_URL
        env["HTTPS_PROXY"] = PROXY_URL

    result = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=count * 120)
    return {
        "worker": worker_id,
        "range": f"{start}-{end}",
        "output": result.stdout[-1000:],
        "error": result.stderr[-500:] if result.stderr else ""
    }

# Split work across workers
batch_size = math.ceil(COUNT / WORKERS)
batches = []
for i in range(WORKERS):
    start = i * batch_size + 1
    end = min((i + 1) * batch_size, COUNT)
    if start <= COUNT:
        batches.append((start, end, i + 1))

print(f"Splitting {COUNT} accounts across {len(batches)} workers:")
for start, end, wid in batches:
    print(f"  Worker {wid}: accounts {start}-{end}")
print()

# Run parallel
with ThreadPoolExecutor(max_workers=WORKERS) as executor:
    futures = {executor.submit(run_batch, s, e, w): w for s, e, w in batches}
    for future in as_completed(futures):
        result = future.result()
        print(f"Worker {result['worker']} done ({result['range']})")
        if result['error']:
            print(f"  Error: {result['error'][:200]}")

print("\n=== All workers done! ===")
```

### Step 6: Check Results

```python
# Check accounts created
if os.path.exists("accounts.txt"):
    with open("accounts.txt") as f:
        accounts = f.readlines()
    print(f"Total accounts: {len(accounts)}")
    print("\nLast 5:")
    for a in accounts[-5:]:
        print(f"  {a.strip()}")
else:
    print("No accounts.txt found")

# Check API keys
if os.path.exists("500.txt"):
    with open("500.txt") as f:
        keys = f.readlines()
    print(f"\nTotal API keys: {len(keys)}")
    print(f"Last key: {keys[-1].strip()[:20]}...")
```

---

## Proxy Configuration

### DataImpulse (Recommended for Mass)

Rotating residential proxy. New IP per request.

```
http://997616a254f42231d6bc:2b18a1af1ffcf881@gw.dataimpulse.com:823
```

### Webshare (Backbone)

Static residential proxy. Same IP per session.

```
http://hpeigrcr-1:ajim54op2rq6@p.webshare.io:80
```

Users: hpeigrcr-1 to hpeigrcr-10

### No Proxy

Leave `PROXY_URL` empty.

---

## Worker Configuration

| Server | Workers | Batch Size |
|---|---|---|
| 2 vCPU | 1 | all |
| 8 vCPU | 2 | 5 each |
| 16 vCPU | 4 | 3 each |
| 160 vCPU | 4-8 | auto |

> Each worker opens its own browser. More workers = faster but more RAM.
> 1 browser instance = ~300-500MB RAM.

---

## Python3 CLI Usage (run.py)

Standalone script with proxy + worker support. No Jupyter needed.

### Basic

```bash
# Interactive mode (asks for count)
python3 run.py

# 10 accounts
python3 run.py 10

# 10 accounts, headless
python3 run.py 10 --headless
```

### With Proxy

```bash
# DataImpulse rotating (preset)
python3 run.py 10 --proxy dataimpulse

# Webshare backbone (preset)
python3 run.py 10 --proxy webshare

# Custom proxy
python3 run.py 10 --proxy http://user:pass@host:port

# No proxy (default)
python3 run.py 10
```

### With Workers (Parallel)

```bash
# 4 parallel workers
python3 run.py 10 --workers 4

# 8 workers, headless, with proxy
python3 run.py 50 --workers 8 --headless --proxy dataimpulse

# Short flags
python3 run.py 50 -w 8 -p dataimpulse --headless
```

### Full Example (160 vCPU Server)

```bash
# 100 accounts, 8 workers, headless, DataImpulse proxy
python3 run.py 100 --workers 8 --headless --proxy dataimpulse
```

### CLI Arguments

| Arg | Short | Default | Description |
|---|---|---|---|
| `count` | — | interactive | Number of accounts to create |
| `--workers N` | `-w` | 1 | Parallel workers |
| `--proxy URL` | `-p` | none | Proxy URL or preset (dataimpulse/webshare) |
| `--headless` | — | false | Run browser without window |

### Proxy Presets

| Name | URL |
|---|---|
| `dataimpulse` | `http://997616a254f42231d6bc:2b18a1af1ffcf881@gw.dataimpulse.com:823` |
| `webshare` | `http://hpeigrcr-1:ajim54op2rq6@p.webshare.io:80` |

---

## Single Account (farm.py)

```bash
# Single account
python3 farm.py 1 --headless

# 10 accounts (sequential)
python3 farm.py 10 --headless

# With proxy
HTTP_PROXY=http://user:pass@host:port python3 farm.py 5 --headless
```

---

## Output Files

| File | Content |
|---|---|
| `accounts.txt` | `email\tpassword\tapi_key` per line |
| `500.txt` | API keys only (sk-...) |
| `debug_*.png` | Screenshots on failure |

---

## Troubleshooting

| Issue | Fix |
|---|---|
| `Extension dir not found` | Make sure `extensions/buster/` exists |
| `playwright not found` | `pip install playwright && playwright install chromium` |
| Captcha never solved | Buster may be rate-limited, try again later |
| OTP timeout | T-Mail may be down, try different domain |
| Browser crash | Reduce workers, increase RAM |
| Proxy timeout | Try different proxy or disable |
