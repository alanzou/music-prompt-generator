import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, Page, BrowserContext

from prompt_template import ANALYSIS_PROMPT

GEMINI_URL = "https://gemini.google.com/app"
DEFAULT_CHROME_PROFILE = os.path.expandvars(
    r"%LOCALAPPDATA%\Google\Chrome\User Data"
)


def analyze_audio(
    audio_path: str,
    chrome_profile: str | None = None,
    timeout: int = 120,
) -> str:
    profile = chrome_profile or DEFAULT_CHROME_PROFILE
    audio_file = Path(audio_path).resolve()

    if not audio_file.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_file}")

    with sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            user_data_dir=profile,
            headless=False,
            channel="chrome",
            args=["--disable-blink-features=AutomationControlled"],
            timeout=30000,
        )

        try:
            page = context.new_page()
            return _run_gemini_analysis(page, audio_file, timeout)
        finally:
            context.close()


def _run_gemini_analysis(page: Page, audio_file: Path, timeout: int) -> str:
    page.goto(GEMINI_URL, wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(3000)

    _upload_audio(page, audio_file)
    _send_prompt(page, ANALYSIS_PROMPT)

    return _wait_and_extract_response(page, timeout)


def _upload_audio(page: Page, audio_file: Path) -> None:
    file_input = page.locator('input[type="file"]')
    if file_input.count() > 0:
        file_input.first.set_input_files(str(audio_file))
        page.wait_for_timeout(2000)
        return

    upload_button = page.locator(
        'button[aria-label*="upload" i], '
        'button[aria-label*="file" i], '
        'button[aria-label*="attach" i], '
        'button[data-tooltip*="Upload" i], '
        '[class*="upload"], '
        '[class*="attach"]'
    ).first

    with page.expect_file_chooser(timeout=10000) as fc_info:
        upload_button.click()

    file_chooser = fc_info.value
    file_chooser.set_files(str(audio_file))
    page.wait_for_timeout(3000)


def _send_prompt(page: Page, prompt: str) -> None:
    input_area = page.locator(
        '[contenteditable="true"], '
        'textarea[aria-label*="prompt" i], '
        'div[role="textbox"], '
        '.ql-editor, '
        'rich-textarea [contenteditable]'
    ).first

    input_area.wait_for(state="visible", timeout=10000)
    input_area.click()
    input_area.fill("")
    page.wait_for_timeout(500)

    for chunk in _chunk_text(prompt, 500):
        input_area.type(chunk, delay=10)
        page.wait_for_timeout(100)

    page.wait_for_timeout(1000)

    send_button = page.locator(
        'button[aria-label*="Send" i], '
        'button[aria-label*="submit" i], '
        'button[data-tooltip*="Send" i], '
        '.send-button, '
        'button[mat-icon-button] mat-icon'
    ).first

    send_button.wait_for(state="visible", timeout=5000)
    send_button.click()


def _wait_and_extract_response(page: Page, timeout: int) -> str:
    page.wait_for_timeout(5000)

    deadline = time.time() + timeout
    last_text = ""
    stable_count = 0
    required_stability = 3

    while time.time() < deadline:
        response_elements = page.locator(
            '.model-response-text, '
            '.response-content, '
            '[class*="response"] .markdown, '
            '.message-content, '
            'message-content .markdown-main-panel, '
            'model-response .markdown'
        )

        if response_elements.count() > 0:
            current_text = response_elements.last.inner_text()

            if current_text == last_text and len(current_text) > 50:
                stable_count += 1
                if stable_count >= required_stability:
                    return current_text
            else:
                stable_count = 0
                last_text = current_text

        is_generating = page.locator(
            'button[aria-label*="Stop" i], '
            '.loading-indicator, '
            '[class*="generating"], '
            '.thinking-indicator'
        )
        if is_generating.count() == 0 and last_text and len(last_text) > 50:
            page.wait_for_timeout(3000)
            final = page.locator(
                '.model-response-text, '
                '.response-content, '
                '[class*="response"] .markdown, '
                '.message-content, '
                'message-content .markdown-main-panel, '
                'model-response .markdown'
            )
            if final.count() > 0:
                return final.last.inner_text()

        page.wait_for_timeout(2000)

    if last_text:
        return last_text

    _save_debug_screenshot(page)
    raise TimeoutError(
        f"Gemini did not respond within {timeout}s. "
        "Check screenshots/ for debugging."
    )


def _save_debug_screenshot(page: Page) -> None:
    screenshots_dir = Path("screenshots")
    screenshots_dir.mkdir(exist_ok=True)
    timestamp = int(time.time())
    page.screenshot(path=str(screenshots_dir / f"debug_{timestamp}.png"))


def _chunk_text(text: str, size: int) -> list[str]:
    return [text[i:i + size] for i in range(0, len(text), size)]
