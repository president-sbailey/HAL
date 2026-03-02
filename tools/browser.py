"""Browser tool — Playwright-based web browsing."""

from __future__ import annotations

from typing import Optional

from tools.registry import Tool, ToolRegistry


async def browser_navigate(url: str, headless: bool = True) -> str:
    """Navigate to a URL and return page text."""
    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=headless)
            page = await browser.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            text = await page.inner_text("body")
            await browser.close()
            # Truncate to avoid overwhelming Claude context
            return text[:8000] if len(text) > 8000 else text
    except Exception as exc:
        return f"[browser error] {exc}"


async def browser_screenshot(url: str, headless: bool = True) -> str:
    """Take a screenshot of a URL and return description."""
    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=headless)
            page = await browser.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            screenshot = await page.screenshot()
            await browser.close()
            return f"[screenshot taken, {len(screenshot)} bytes — cannot display in text mode]"
    except Exception as exc:
        return f"[browser error] {exc}"


def register_browser(registry: ToolRegistry, headless: bool = True) -> None:
    async def _navigate(url: str) -> str:
        return await browser_navigate(url, headless=headless)

    async def _click_and_get(url: str, selector: str) -> str:
        try:
            from playwright.async_api import async_playwright

            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=headless)
                page = await browser.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await page.click(selector)
                await page.wait_for_load_state("domcontentloaded")
                text = await page.inner_text("body")
                await browser.close()
                return text[:8000] if len(text) > 8000 else text
        except Exception as exc:
            return f"[browser error] {exc}"

    async def _fill_and_submit(url: str, selector: str, value: str,
                               submit_selector: Optional[str] = None) -> str:
        try:
            from playwright.async_api import async_playwright

            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=headless)
                page = await browser.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await page.fill(selector, value)
                if submit_selector:
                    await page.click(submit_selector)
                else:
                    await page.keyboard.press("Enter")
                await page.wait_for_load_state("domcontentloaded")
                text = await page.inner_text("body")
                await browser.close()
                return text[:8000] if len(text) > 8000 else text
        except Exception as exc:
            return f"[browser error] {exc}"

    registry.register(Tool(
        name="browser_navigate",
        description="Navigate to a URL and return the page text content.",
        input_schema={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "The URL to navigate to."},
            },
            "required": ["url"],
        },
        fn=_navigate,
    ))

    registry.register(Tool(
        name="browser_click",
        description="Navigate to a URL, click a CSS selector, and return the resulting page text.",
        input_schema={
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "selector": {"type": "string", "description": "CSS selector to click."},
            },
            "required": ["url", "selector"],
        },
        fn=_click_and_get,
    ))

    registry.register(Tool(
        name="browser_fill",
        description="Navigate to a URL, fill a form field, submit, and return the result.",
        input_schema={
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "selector": {"type": "string", "description": "CSS selector for the input field."},
                "value": {"type": "string", "description": "Value to fill in."},
                "submit_selector": {
                    "type": "string",
                    "description": "CSS selector for the submit button. If omitted, presses Enter.",
                },
            },
            "required": ["url", "selector", "value"],
        },
        fn=_fill_and_submit,
    ))
