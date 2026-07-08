"""
Mimo (platform.xiaomimimo.com) account farmer.

Flow per account:
  1. Launch fresh Chromium with Buster captcha solver loaded.
  2. Generate disposable inbox at https://mail.zyvenox.my.id.
  3. Direct-navigate to Xiaomi /register (skip the Sign in/Sign up tab dance).
  4. Fill form (US region, email, password) and click Next.
  5. If reCAPTCHA appears: click "I'm not a robot", then Buster's
     `.button-holder.help-button-holder` in the challenge iframe.
  6. Poll the temp inbox for the 6-digit OTP.
  7. Submit OTP, accept Terms dialog, create one API key.
  8. Append `sk-...` to api.txt and email/password/key tuple to accounts.txt.

Run:
    python farm.py [count]
"""

from __future__ import annotations

import random
import re
import string
import sys
import time
from pathlib import Path

from playwright.sync_api import (
    BrowserContext,
    Frame,
    Page,
    TimeoutError as PWTimeout,
    sync_playwright,
)

try:
    from playwright_stealth import Stealth
    _STEALTH = Stealth()
except Exception:
    _STEALTH = None

ROOT = Path(__file__).parent
EXT_DIR = ROOT / "extensions" / "buster"
PROFILE_BASE = ROOT / ".profiles"
API_FILE = ROOT / "500.txt"
ACCOUNTS_FILE = ROOT / "accounts.txt"

TMAIL_URL = "https://mail.zyvenox.my.id/"
XIAOMI_CONSOLE = "https://platform.xiaomimimo.com/console/"

TMAIL_DOMAINS = [
    "zyvenox.my.id",
    "zyvenox.web.id",
    "axiomflow.my.id",
    "cortexwire.my.id",
    "novusphere.my.id",
    "quantixdev.my.id",
]


def rand_username(prefix: str = "mimo") -> str:
    return prefix + "".join(random.choices(string.ascii_lowercase + string.digits, k=8))


def rand_password() -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=10)) + "!2"


def launch_browser(p, headless: bool = False, proxy: str = "") -> BrowserContext:
    PROFILE_BASE.mkdir(exist_ok=True)
    profile = PROFILE_BASE / f"p_{int(time.time() * 1000)}_{random.randint(1000, 9999)}"
    profile.mkdir(exist_ok=True)
    args = [
        f"--disable-extensions-except={EXT_DIR}",
        f"--load-extension={EXT_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if headless:
        # New headless mode (--headless=new) supports extensions; the old one doesn't.
        args.append("--headless=new")
        args.append("--disable-blink-features=AutomationControlled")
    if proxy:
        # Playwright proxy format: {server: "http://...", username: "...", password: "..."}
        # Also pass --proxy-server to Chromium directly
        args.append(f"--proxy-server={proxy}")

    launch_opts = dict(
        user_data_dir=str(profile),
        headless=False,  # we drive headless via --headless=new arg above
        args=args,
        viewport={"width": 1280, "height": 800},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ) if headless else None,
    )
    if proxy:
        # Parse proxy URL for Playwright proxy option
        from urllib.parse import urlparse
        parsed = urlparse(proxy)
        proxy_opts = {"server": f"{parsed.scheme}://{parsed.hostname}:{parsed.port}"}
        if parsed.username:
            proxy_opts["username"] = parsed.username
        if parsed.password:
            proxy_opts["password"] = parsed.password
        launch_opts["proxy"] = proxy_opts

    ctx = p.chromium.launch_persistent_context(**launch_opts)
    if headless and _STEALTH is not None:
        try:
            _STEALTH.apply_stealth_sync(ctx)
        except Exception as e:
            print(f"    stealth apply failed: {e}")
    return ctx


from urllib.parse import urlparse


def page_host(page: Page) -> str:
    try:
        return (urlparse(page.url).hostname or "").lower()
    except Exception:
        return ""


def is_on_platform(page: Page) -> bool:
    return page_host(page) == "platform.xiaomimimo.com"


def find_frame(page: Page, url_part: str) -> Frame | None:
    for f in page.frames:
        if url_part in (f.url or ""):
            return f
    return None


def append_line(path: Path, line: str) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line.rstrip() + "\n")


def create_tmail(page: Page, username: str, domain: str) -> str:
    page.goto(TMAIL_URL, wait_until="domcontentloaded")
    page.wait_for_timeout(800)
    page.fill('input[placeholder*="janesmith"]', username)
    # Domain selector is a hidden <select> driven by JS.
    page.evaluate(
        """(d) => {
            for (const s of document.querySelectorAll('select')) {
                if (Array.from(s.options).some(o => o.value === d)) {
                    s.value = d;
                    s.dispatchEvent(new Event('change', { bubbles: true }));
                    return;
                }
            }
        }""",
        domain,
    )
    page.click('button:has-text("Create Address")')
    page.wait_for_timeout(1500)
    return f"{username}@{domain}"


def wait_for_otp(page: Page, timeout_s: int = 45) -> str:
    """Poll T-Mail tab for a Xiaomi OTP. Email body is rendered in an iframe."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        # Click latest Xiaomi message preview if present.
        page.evaluate(
            """() => {
                for (const el of document.querySelectorAll('*')) {
                    const t = (el.textContent || '').trim();
                    if (t.startsWith('Xiaomi Account verification code') && el.children.length < 5) {
                        el.click();
                        return;
                    }
                }
            }"""
        )
        page.wait_for_timeout(1000)
        code = page.evaluate(
            """() => {
                for (const f of document.querySelectorAll('iframe')) {
                    try {
                        const m = f.contentDocument.body.innerText.match(/verification code is\\s*(\\d{6})/i);
                        if (m) return m[1];
                    } catch (_) {}
                }
                return null;
            }"""
        )
        if code:
            return code
        page.wait_for_timeout(2000)
    raise TimeoutError("OTP did not arrive within timeout")


def register_xiaomi(page: Page, email: str, password: str) -> None:
    # Direct-navigate to /register; the tab toggle on /login flaky.
    page.goto(XIAOMI_CONSOLE, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=15_000)
    except PWTimeout:
        pass
    login_url = page.url
    if "/login" not in login_url:
        raise RuntimeError(f"unexpected URL after console redirect: {login_url}")
    register_url = login_url.replace("/login/password", "/register").replace("/login", "/register")
    page.goto(register_url, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=15_000)
    except PWTimeout:
        pass
    page.wait_for_selector('input[name="email"]', timeout=20_000)
    page.wait_for_timeout(1000)

    # Open region dropdown and pick US.
    page.evaluate(
        """() => {
            for (const b of document.querySelectorAll('button')) {
                if ((b.textContent || '').trim() === 'Region') { b.click(); return; }
            }
        }"""
    )
    page.wait_for_timeout(800)
    page.evaluate(
        """() => {
            for (const el of document.querySelectorAll('*')) {
                if (el.children.length === 0 && el.textContent.trim() === 'United States') {
                    el.click();
                    return;
                }
            }
        }"""
    )
    page.wait_for_timeout(800)

    page.fill('input[name="email"]', email)
    page.fill('input[name="password"]', password)
    page.fill('input[name="repassword"]', password)
    page.click("input.ant-checkbox-input")
    page.wait_for_timeout(400)

    # Click Next.
    page.evaluate(
        """() => {
            for (const b of document.querySelectorAll('button')) {
                if ((b.textContent || '').trim() === 'Next' && !b.disabled) { b.click(); return; }
            }
        }"""
    )


def solve_captcha(page: Page, max_buster_clicks: int = 3) -> bool:
    """Drive reCAPTCHA + Buster. Returns True on success.

    1) Tick anchor checkbox.
    2) When the challenge bframe + Buster button appears, click it.
    3) Wait up to 30s for solved state. If still not solved, click Buster again
       (up to `max_buster_clicks` times total).
    4) Returns False if all retries fail; caller should reload the page.
    """
    page.wait_for_timeout(2500)
    if not any("recaptcha" in (f.url or "") for f in page.frames):
        return True  # no captcha at all

    anchor_frame = None
    for f in page.frames:
        u = f.url or ""
        if "recaptcha" in u and "anchor" in u:
            anchor_frame = f
            break
    if anchor_frame is None:
        return True

    try:
        anchor_frame.locator("#recaptcha-anchor").click(timeout=5000)
    except Exception:
        pass
    page.wait_for_timeout(2000)

    def is_solved() -> bool:
        u = page.url or ""
        if "/email/verify" in u or is_on_platform(page):
            return True
        try:
            return bool(
                anchor_frame.evaluate(
                    """() => {
                        const a = document.querySelector('#recaptcha-anchor');
                        return a && a.getAttribute('aria-checked') === 'true';
                    }"""
                )
            )
        except Exception:
            return False

    def click_buster_when_ready(timeout_s: int = 30) -> bool:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if is_solved():
                return True
            bframe = find_frame(page, "bframe")
            if bframe:
                try:
                    holder = bframe.locator(".button-holder.help-button-holder")
                    if holder.count() > 0:
                        holder.first.click(timeout=3000)
                        return True
                except Exception:
                    pass
            page.wait_for_timeout(1500)
        return False

    for attempt in range(1, max_buster_clicks + 1):
        if is_solved():
            print(f"    captcha passed without challenge")
            return True
        print(f"    captcha attempt {attempt}/{max_buster_clicks} — clicking Buster...")
        if not click_buster_when_ready(timeout_s=30):
            print("    Buster button not found in challenge frame")
            continue
        # Wait up to 30s for solve.
        wait_deadline = time.time() + 30
        while time.time() < wait_deadline:
            if is_solved():
                print(f"    captcha solved on attempt {attempt}")
                page.wait_for_timeout(1500)
                return True
            page.wait_for_timeout(1000)
        print(f"    captcha attempt {attempt} did not solve, retrying...")

    print("    WARNING: all Buster attempts failed")
    return False


def submit_otp(page: Page, code: str) -> None:
    # If we're already past the OTP page (Xiaomi sometimes auto-verifies after
    # captcha), skip ticket input.
    if "/email/verify" not in page.url:
        return
    try:
        page.wait_for_selector('input[name="ticket"]', timeout=5000)
    except PWTimeout:
        return
    page.fill('input[name="ticket"]', code)
    page.evaluate(
        """() => {
            for (const b of document.querySelectorAll('button')) {
                if ((b.textContent || '').trim() === 'Submit' && !b.disabled) { b.click(); return; }
            }
        }"""
    )
    page.wait_for_url(re.compile(r"platform\.xiaomimimo\.com"), timeout=60_000)


def accept_terms(page: Page) -> None:
    try:
        page.wait_for_selector('div[role="dialog"] input[type="checkbox"]', timeout=15_000)
    except PWTimeout:
        return
    page.click('div[role="dialog"] input[type="checkbox"]')
    page.wait_for_timeout(400)
    page.click('div[role="dialog"] button:has-text("Confirm")')
    page.wait_for_timeout(2000)


def create_api_key(page: Page, name: str) -> str:
    page.goto("https://platform.xiaomimimo.com/console/api-keys", wait_until="domcontentloaded")
    page.wait_for_timeout(1500)
    page.click('button:has-text("Create API Key")')
    page.wait_for_selector('input[placeholder="Please enter"]', timeout=10_000)
    page.fill('input[placeholder="Please enter"]', name)
    page.evaluate(
        """() => {
            for (const b of document.querySelectorAll('button')) {
                const t = (b.textContent || '').trim();
                if ((t === 'Confirm' || t === 'OK' || t === 'Create') && !b.disabled && b.offsetParent) {
                    b.click(); return;
                }
            }
        }"""
    )
    page.wait_for_timeout(2500)
    key = page.evaluate(
        """() => {
            for (const i of document.querySelectorAll('input')) {
                const v = (i.value || '').trim();
                if (v.startsWith('sk-') && !v.includes('*')) return v;
            }
            return null;
        }"""
    )
    if not key:
        raise RuntimeError("API key not found in modal")
    return key


def run_one(ctx: BrowserContext, idx: int) -> dict:
    domain = random.choice(TMAIL_DOMAINS)
    username = rand_username()
    email = f"{username}@{domain}"
    password = rand_password()

    tmail_page = ctx.new_page()
    create_tmail(tmail_page, username, domain)

    xiaomi_page = ctx.new_page()

    # Try register + captcha solve up to 2 page reloads.
    MAX_REGISTER_RETRIES = 2
    for attempt in range(1, MAX_REGISTER_RETRIES + 1):
        register_xiaomi(xiaomi_page, email, password)
        if solve_captcha(xiaomi_page):
            break
        if attempt < MAX_REGISTER_RETRIES:
            print(f"    captcha unrecoverable, reloading and retrying ({attempt}/{MAX_REGISTER_RETRIES})...")
            xiaomi_page.wait_for_timeout(2000)
        else:
            raise RuntimeError("captcha could not be solved after retries")
    xiaomi_page.wait_for_timeout(2000)

    # Check if we already landed on the platform (auto-verified).
    if is_on_platform(xiaomi_page):
        print(f"  [{idx}] auto-verified after captcha (no OTP needed)")
    else:
        otp = wait_for_otp(tmail_page)
        print(f"  [{idx}] OTP={otp}")
        submit_otp(xiaomi_page, otp)
    accept_terms(xiaomi_page)
    key = create_api_key(xiaomi_page, f"key-{int(time.time())}")

    append_line(API_FILE, key)
    append_line(ACCOUNTS_FILE, f"{email}\t{password}\t{key}")

    tmail_page.close()
    xiaomi_page.close()
    return {"email": email, "password": password, "key": key}


def main() -> None:
    if not EXT_DIR.exists():
        sys.exit(f"Extension dir not found: {EXT_DIR}")

    args = sys.argv[1:]
    headless = "--headless" in args
    args = [a for a in args if a != "--headless"]

    # Parse --proxy
    proxy = ""
    proxy_idx = -1
    for i, a in enumerate(args):
        if a == "--proxy" and i + 1 < len(args):
            proxy = args[i + 1]
            proxy_idx = i
            break
    if proxy_idx >= 0:
        args = args[:proxy_idx] + args[proxy_idx + 2:]

    if args:
        try:
            count = int(args[0])
        except ValueError:
            sys.exit(f"Invalid count: {args[0]!r} (must be a number)")
    else:
        while True:
            try:
                raw = input("Berapa akun yang mau dibuat? [default 1]: ").strip()
            except EOFError:
                raw = ""
            if not raw:
                count = 1
                break
            try:
                count = int(raw)
                if count < 1:
                    print("  Minimal 1, coba lagi.")
                    continue
                break
            except ValueError:
                print("  Bukan angka, coba lagi.")

        if not headless:
            try:
                hl = input("Jalankan headless (tanpa tampilan browser)? [y/N]: ").strip().lower()
            except EOFError:
                hl = ""
            if hl in ("y", "yes"):
                headless = True

        print(f"  -> akan membuat {count} akun{' (headless)' if headless else ''}\n")

    with sync_playwright() as p:
        for i in range(1, count + 1):
            print(f"[{i}/{count}] starting{' (headless)' if headless else ''}...")
            ctx = launch_browser(p, headless=headless, proxy=proxy)
            try:
                info = run_one(ctx, i)
                print(f"  [{i}] OK email={info['email']} key={info['key'][:14]}...")
            except Exception as e:
                print(f"  [{i}] FAILED: {e}")
                # Snapshot all open pages for debug.
                for j, pg in enumerate(ctx.pages):
                    if pg.is_closed():
                        continue
                    try:
                        path = ROOT / f"debug_{i}_{j}.png"
                        pg.screenshot(path=str(path), full_page=True)
                        print(f"    saved {path.name} url={pg.url[:80]}")
                    except Exception:
                        pass
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass


if __name__ == "__main__":
    main()
