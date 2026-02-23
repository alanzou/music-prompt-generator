import time
from pathlib import Path

from playwright.sync_api import sync_playwright, Page, BrowserContext

from prompt_template import ANALYSIS_PROMPT

GEMINI_URL = "https://gemini.google.com/app"
DEFAULT_CDP_PORT = 9222
PROFILE_DIR = Path(__file__).parent / ".browser_profile"


def analyze_audio(
    audio_path: str,
    chrome_profile: str | None = None,
    timeout: int = 120,
) -> str:
    audio_file = Path(audio_path).resolve()
    if not audio_file.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_file}")

    with sync_playwright() as pw:
        cdp_url = f"http://127.0.0.1:{DEFAULT_CDP_PORT}"

        if _is_cdp_available(cdp_url):
            print("       Connecting to existing Chrome via CDP...")
            browser = pw.chromium.connect_over_cdp(cdp_url, timeout=10000)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.new_page()
            try:
                return _run_gemini_analysis(page, audio_file, timeout)
            finally:
                page.close()

        profile_path = chrome_profile or str(PROFILE_DIR)
        _clean_stale_locks(Path(profile_path))
        first_run = not Path(profile_path).exists()

        if first_run:
            print("       First run — a browser will open for you to sign in to Google.")
            print("       After signing in, the session will be saved for future runs.")

        print("       Launching browser...")
        context = pw.chromium.launch_persistent_context(
            user_data_dir=profile_path,
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
            ],
            timeout=30000,
        )

        page = context.new_page()
        try:
            result = _run_gemini_analysis(page, audio_file, timeout)
            return result
        finally:
            context.close()


def _clean_stale_locks(profile_path: Path) -> None:
    for lock_file in ["lockfile", "SingletonLock", "SingletonCookie", "SingletonSocket"]:
        p = profile_path / lock_file
        if p.exists():
            p.unlink(missing_ok=True)
    default_lock = profile_path / "Default" / "LOCK"
    if default_lock.exists():
        default_lock.unlink(missing_ok=True)


def _is_cdp_available(cdp_url: str) -> bool:
    try:
        import urllib.request
        req = urllib.request.Request(f"{cdp_url}/json/version", method="GET")
        with urllib.request.urlopen(req, timeout=2):
            return True
    except Exception:
        return False


def _run_gemini_analysis(page: Page, audio_file: Path, timeout: int) -> str:
    page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(5000)
    _save_debug_screenshot(page, "01_loaded")

    if _needs_sign_in(page):
        print("\n       ⚠ Not signed in to Google. Please sign in in the browser window.")
        print("       Waiting up to 120s for sign-in...")
        _wait_for_sign_in(page, 120)
        page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        _save_debug_screenshot(page, "01b_signed_in")

    _upload_audio(page, audio_file)
    _save_debug_screenshot(page, "02_uploaded")

    _send_prompt(page, ANALYSIS_PROMPT)
    _save_debug_screenshot(page, "03_sent")

    return _wait_and_extract_response(page, timeout)


def _needs_sign_in(page: Page) -> bool:
    url = page.url
    if "accounts.google.com" in url:
        return True
    sign_in = page.locator(
        'a:has-text("Sign in"), '
        'button:has-text("Sign in")'
    )
    return sign_in.count() > 0


def _wait_for_sign_in(page: Page, timeout: int) -> None:
    if "accounts.google.com" not in page.url:
        sign_in_link = page.locator('a:has-text("Sign in"), button:has-text("Sign in")').first
        if sign_in_link.count() > 0:
            sign_in_link.click()
            page.wait_for_timeout(2000)

    deadline = time.time() + timeout
    while time.time() < deadline:
        url = page.url
        if "gemini.google.com" in url:
            page.wait_for_timeout(3000)
            if not _needs_sign_in(page):
                print("       ✓ Signed in successfully!")
                return

        page.wait_for_timeout(3000)

    raise TimeoutError("Sign-in timed out. Please try again.")


def _upload_audio(page: Page, audio_file: Path) -> None:
    file_input = page.locator('input[type="file"]')
    if file_input.count() > 0:
        file_input.first.set_input_files(str(audio_file))
        page.wait_for_timeout(5000)
        return

    prompt_area = page.locator(
        '[class*="input-area"], '
        '[class*="prompt-area"], '
        'form, '
        '[class*="chat-input"]'
    )

    plus_found = False
    if prompt_area.count() > 0:
        plus_in_area = prompt_area.first.locator('button').first
        if plus_in_area.count() > 0:
            plus_in_area.click()
            plus_found = True

    if not plus_found:
        info = page.evaluate("""() => {
            const buttons = Array.from(document.querySelectorAll('button'));
            return buttons.map(b => ({
                text: b.innerText.trim().substring(0, 30),
                aria: b.getAttribute('aria-label') || '',
                rect: b.getBoundingClientRect(),
                visible: b.offsetParent !== null,
                classes: b.className.substring(0, 80),
            })).filter(b => b.visible && b.rect.y > 250);
        }""")

        for btn_info in info:
            label = (btn_info.get("aria", "") + " " + btn_info.get("text", "")).lower()
            classes = btn_info.get("classes", "").lower()
            if ("add" in label or "upload" in label or "attach" in label
                    or "file" in label or btn_info.get("text", "") == "+"
                    or "add" in classes):
                x = btn_info["rect"]["x"] + btn_info["rect"]["width"] / 2
                y = btn_info["rect"]["y"] + btn_info["rect"]["height"] / 2
                page.mouse.click(x, y)
                plus_found = True
                break

    if not plus_found:
        _save_debug_screenshot(page, "upload_no_plus")
        raise RuntimeError("Could not find the '+' upload button")

    page.wait_for_timeout(2000)
    _save_debug_screenshot(page, "upload_menu_opened")

    upload_option = page.locator(
        '[role="menuitem"]:has-text("Upload"), '
        'li:has-text("Upload"), '
        'button:has-text("Upload file"), '
        'span:has-text("Upload file"), '
        '[class*="menu"] :has-text("Upload")'
    )

    if upload_option.count() > 0:
        with page.expect_file_chooser(timeout=15000) as fc_info:
            upload_option.first.click()
        file_chooser = fc_info.value
        file_chooser.set_files(str(audio_file))
        page.wait_for_timeout(5000)
        return

    file_input2 = page.locator('input[type="file"]')
    if file_input2.count() > 0:
        file_input2.first.set_input_files(str(audio_file))
        page.wait_for_timeout(5000)
        return

    _save_debug_screenshot(page, "upload_failed")
    raise RuntimeError(
        "Could not upload audio file via Gemini UI. "
        "Check screenshots/ for debugging."
    )


def _send_prompt(page: Page, prompt: str) -> None:
    input_area = page.locator(
        'div[role="textbox"], '
        '[contenteditable="true"], '
        'textarea[aria-label*="prompt" i], '
        '.ql-editor, '
        'rich-textarea [contenteditable]'
    ).first

    input_area.wait_for(state="visible", timeout=10000)
    input_area.click()
    page.wait_for_timeout(500)

    page.evaluate("""(text) => {
        const el = document.querySelector(
            'div[role="textbox"], [contenteditable="true"], .ql-editor'
        );
        if (el) {
            el.focus();
            el.innerText = text;
            el.dispatchEvent(new Event('input', { bubbles: true }));
        }
    }""", prompt)
    page.wait_for_timeout(1000)

    send_button = page.locator(
        'button[aria-label*="Send" i], '
        'button[aria-label*="submit" i], '
        'button[data-tooltip*="Send" i], '
        '.send-button'
    ).first

    send_button.wait_for(state="visible", timeout=5000)
    send_button.click()


def _wait_and_extract_response(page: Page, timeout: int) -> str:
    page.wait_for_timeout(8000)

    deadline = time.time() + timeout
    last_text = ""
    stable_count = 0
    required_stability = 3

    while time.time() < deadline:
        current_text = _extract_last_response(page)

        if current_text:

            if current_text == last_text and len(current_text) > 50:
                stable_count += 1
                if stable_count >= required_stability:
                    _save_debug_screenshot(page, "04_done")
                    return current_text
            else:
                stable_count = 0
                last_text = current_text

        is_generating = page.locator(
            'button[aria-label*="Stop" i], '
            '[class*="loading"], '
            '[class*="generating"], '
            '[class*="thinking"]'
        )
        if is_generating.count() == 0 and last_text and len(last_text) > 50:
            page.wait_for_timeout(5000)
            final_text = _extract_last_response(page)
            if final_text and len(final_text) > 50:
                _save_debug_screenshot(page, "04_done")
                return final_text

        page.wait_for_timeout(3000)

    if last_text:
        _save_debug_screenshot(page, "04_timeout_partial")
        return last_text

    _save_debug_screenshot(page, "04_timeout_empty")
    raise TimeoutError(
        f"Gemini did not respond within {timeout}s. "
        "Check screenshots/ for debugging."
    )


def _extract_last_response(page: Page) -> str:
    text = page.evaluate("""() => {
        const selectors = [
            'model-response .markdown',
            'message-content .markdown-main-panel',
            '.model-response-text',
            '.response-content',
            '.message-content',
        ];
        for (const sel of selectors) {
            const els = document.querySelectorAll(sel);
            if (els.length > 0) {
                const last = els[els.length - 1];
                const text = last.innerText || last.textContent;
                if (text && text.length > 20) return text;
            }
        }
        return '';
    }""")
    return text or ""


def _save_debug_screenshot(page: Page, label: str = "debug") -> None:
    screenshots_dir = Path("screenshots")
    screenshots_dir.mkdir(exist_ok=True)
    timestamp = int(time.time())
    path = screenshots_dir / f"{label}_{timestamp}.png"
    try:
        page.screenshot(path=str(path))
    except Exception:
        pass
