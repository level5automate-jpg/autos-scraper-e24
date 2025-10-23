from __future__ import annotations

from typing import Iterable, List, Optional

from playwright.async_api import Page

LIST_URL = "https://www.encuentra24.com/panama-es/autos"

LIST_LINK_SELECTORS: List[str] = [
    "a[href*='/panama-es/autos/']:not([href*='favoritos'])",
    "a.listing-item",
    "[data-testid*='card'] a[href]",
]

DETAIL_SELECTORS = {
    "TITLE": ["h1", "h1[itemprop='name']"],
    "PRICE": ["[class*='price']", ".price", "[data-testid='price']"],
    "DESCRIPTION": [
        "[class*='description']",
        ".description",
        "[data-testid*='desc']",
    ],
    "SELLER_NAME": [
        "[class*='seller'] a",
        "[class*='seller'] [class*='name']",
        "[data-testid*='seller']",
    ],
    "SELLER_PROFILE_URL": [
        "[class*='seller'] a[href]",
        "[data-testid*='seller'] a[href]",
    ],
    "LOCATION": ["[class*='location']", "[data-testid='location']"],
}


async def first_text(page: Page, selectors: Iterable[str]) -> Optional[str]:
    for selector in selectors:
        locator = page.locator(selector).first
        try:
            text = await locator.text_content(timeout=2_000)
        except Exception:
            continue
        if text:
            clean = text.strip()
            if clean:
                return clean
    return None


async def first_href(page: Page, selectors: Iterable[str]) -> Optional[str]:
    for selector in selectors:
        locator = page.locator(selector).first
        try:
            href = await locator.get_attribute("href", timeout=2_000)
        except Exception:
            continue
        if href:
            return href.strip()
    return None
