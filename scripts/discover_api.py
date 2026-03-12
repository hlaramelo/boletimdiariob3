#!/usr/bin/env python3
"""Discover B3 BDI SPA API endpoints by intercepting network requests.

Usage:
    python scripts/discover_api.py

This script launches a browser, navigates to the BDI SPA, and logs all
XHR/fetch requests to help identify JSON API endpoints that can be called
directly without browser rendering.
"""

import asyncio
import json
from datetime import datetime

try:
    from playwright.async_api import async_playwright
except ImportError:
    print("playwright is required: pip install playwright && playwright install")
    exit(1)


async def main():
    discovered: list[dict] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="pt-BR",
        )
        page = await context.new_page()

        # Intercept network requests
        async def on_response(response):
            url = response.url
            # Filter for API-like requests
            if any(
                pattern in url
                for pattern in ["api", "tabelas", "download", "bdi", "json"]
            ):
                content_type = response.headers.get("content-type", "")
                entry = {
                    "url": url,
                    "status": response.status,
                    "method": response.request.method,
                    "content_type": content_type,
                    "timestamp": datetime.now().isoformat(),
                }
                discovered.append(entry)
                print(f"  [{response.status}] {response.request.method} {url}")
                print(f"          Content-Type: {content_type}")

        page.on("response", on_response)

        print("Navigating to B3 BDI SPA...")
        try:
            await page.goto(
                "https://arquivos.b3.com.br/bdi/tabelas",
                wait_until="networkidle",
                timeout=30000,
            )
            print(f"Page title: {await page.title()}")

            # Wait for dynamic content to load
            await page.wait_for_timeout(5000)

            # Try clicking on table navigation elements to trigger more API calls
            buttons = await page.query_selector_all("button, a[href], .nav-link, .tab")
            print(f"Found {len(buttons)} interactive elements")

            for btn in buttons[:10]:
                try:
                    text = await btn.text_content()
                    if text and text.strip():
                        print(f"  Clicking: {text.strip()[:50]}")
                        await btn.click()
                        await page.wait_for_timeout(2000)
                except Exception:
                    pass

        except Exception as exc:
            print(f"Navigation error (may be CAPTCHA): {exc}")

        await browser.close()

    # Save discovered endpoints
    output_path = "data/discovered_endpoints.json"
    with open(output_path, "w") as f:
        json.dump(discovered, f, indent=2)

    print(f"\nDiscovered {len(discovered)} API endpoints")
    print(f"Saved to {output_path}")


if __name__ == "__main__":
    asyncio.run(main())
