from __future__ import annotations

import argparse
import asyncio
import json
import logging
import random
import re
from typing import Any, Dict, List, Optional, Tuple

from selectolax.parser import HTMLParser
from playwright.async_api import Browser, Playwright, async_playwright
from pydantic import ValidationError

from . import db_supabase, dedupe_sqlite, ml, notify, rules, selectors
from .config import get_settings
from .models.lead import Lead
from .utils import normalize_phone, now_utc, parse_price, primary_user_agent, random_user_agent, sha256

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("app.scrape_e24")


async def fetch_listing_urls(browser: Browser, settings) -> List[str]:
    user_agent = random_user_agent() if settings.UA_ROTATION else primary_user_agent()
    context = await browser.new_context(user_agent=user_agent, locale="es-PA")
    page = await context.new_page()
    await page.goto(selectors.LIST_URL, wait_until="networkidle", timeout=90_000)
    urls: List[str] = []
    seen = set()
    for _ in range(6):
        await asyncio.sleep(random.uniform(0.2, 0.6))
        for link_selector in selectors.LIST_LINK_SELECTORS:
            hrefs = await page.eval_on_selector_all(
                link_selector, "els => els.map(e => e.href || e.getAttribute('href'))"
            )
            for href in hrefs:
                if not href:
                    continue
                if "/autos/" not in href:
                    continue
                if href in seen:
                    continue
                seen.add(href)
                urls.append(href)
        await page.evaluate("window.scrollBy(0, document.body.scrollHeight)")
    await context.close()
    return urls[:40]


async def extract_detail(browser: Browser, url: str, settings) -> Optional[Lead]:
    user_agent = random_user_agent() if settings.UA_ROTATION else primary_user_agent()
    context = await browser.new_context(
        user_agent=user_agent,
        locale="es-PA",
    )
    page = await context.new_page()
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=90_000)
    except Exception as exc:
        logger.warning("Failed to load %s: %s", url, exc)
        await context.close()
        return None

    title = await selectors.first_text(page, selectors.DETAIL_SELECTORS["TITLE"])
    price_text = await selectors.first_text(page, selectors.DETAIL_SELECTORS["PRICE"])
    description = await selectors.first_text(page, selectors.DETAIL_SELECTORS["DESCRIPTION"])
    seller_name = await selectors.first_text(page, selectors.DETAIL_SELECTORS["SELLER_NAME"])
    seller_profile_url = await selectors.first_href(page, selectors.DETAIL_SELECTORS["SELLER_PROFILE_URL"])
    location = await selectors.first_text(page, selectors.DETAIL_SELECTORS["LOCATION"])

    body_text = ""
    try:
        body_text = await page.inner_text("body")
    except Exception:
        pass

    html = await page.content()
    parser = HTMLParser(html)

    phone_candidates = set()
    for node in parser.css("a[href^='tel:']"):
        href = node.attributes.get("href")
        if href:
            phone_candidates.add(href.replace("tel:", ""))
    phone_regex = re.findall(r"\+?\d[\d\s\-]{7,}", body_text or "")
    phone_candidates.update(phone_regex)

    normalized_phone = None
    for cand in phone_candidates:
        normalized = normalize_phone(cand, settings.COUNTRY_CODE)
        if normalized:
            normalized_phone = normalized
            break

    price_numeric = parse_price(price_text)
    raw_payload = {
        "title": title,
        "price_text": price_text,
        "description": description,
        "seller_name": seller_name,
        "seller_profile_url": seller_profile_url,
        "location": location,
        "phones_found": list(phone_candidates),
    }

    lead_dict: Dict[str, Any] = {
        "source": "encuentra24",
        "title": title,
        "price": price_numeric,
        "price_text": price_text,
        "url": page.url,
        "location": location,
        "seller_name": seller_name,
        "seller_profile_url": seller_profile_url,
        "seller_phone": normalized_phone,
        "phone": normalized_phone,
        "raw": raw_payload,
        "description": description,
    }

    try:
        lead = Lead(**lead_dict)
    except ValidationError as exc:
        logger.warning("Lead validation failed for %s: %s", url, exc)
        await context.close()
        return None

    await context.close()
    return lead


async def process_lead(lead: Lead, settings) -> Tuple[Optional[str], bool]:
    text_to_eval = " ".join(
        filter(None, [lead.title or "", lead.raw.get("description", ""), lead.raw.get("title", "")])
    )
    score = rules.rule_score(lead.seller_name, text_to_eval)
    hard = rules.hard_flags(text_to_eval)
    decision = rules.decision(score, hard)
    ml_prob = 1.0
    if decision == "gray":
        ml_prob = ml.predict_proba(lead.model_dump())
        decision = "private" if ml_prob >= 0.6 else "dealer"
    lead_dict = lead.model_dump()
    lead_dict["dealer_score"] = score
    lead_dict["ml_prob_private"] = ml_prob
    lead_dict["is_private_seller"] = decision == "private"
    lead_dict["scraped_at"] = now_utc().isoformat()
    lead_dict["raw"] = lead.raw

    if decision != "private":
        logger.debug("Skipping dealer lead %s (score=%s decision=%s)", lead.url, score, decision)
        return None, False

    is_new = False
    lead_id: Optional[str] = None
    if settings.USE_SUPABASE and settings.SUPABASE_DB_URL:
        pool = await db_supabase.init_db_pool(settings.SUPABASE_DB_URL)
        existing = await pool.fetchval("SELECT id FROM leads WHERE url=$1", lead.url)
        lead_id = await db_supabase.upsert_lead(pool, lead_dict)
        is_new = existing is None
    else:
        lead_id, is_new = await asyncio.to_thread(dedupe_sqlite.upsert_lead, lead_dict)

    if lead.seller_phone:
        if settings.USE_SUPABASE and settings.SUPABASE_DB_URL:
            pool = await db_supabase.init_db_pool(settings.SUPABASE_DB_URL)
            phone_usage = await db_supabase.get_phone_usage_count(pool, lead.seller_phone)
        else:
            phone_usage = await asyncio.to_thread(dedupe_sqlite.get_phone_usage_count, lead.seller_phone)
        lead_dict["phone_usage_count"] = phone_usage

    if is_new and lead_id and settings.GHL_WEBHOOK_URL:
        idempotency_key = sha256(f"{lead.url}:{lead.seller_phone or ''}")
        if settings.USE_SUPABASE and settings.SUPABASE_DB_URL:
            pool = await db_supabase.init_db_pool(settings.SUPABASE_DB_URL)
            delivery_id = await db_supabase.create_delivery_record(pool, lead_id, idempotency_key)
        else:
            delivery_id = await asyncio.to_thread(
                dedupe_sqlite.create_delivery_record, lead_id, idempotency_key
            )
        ok, status_code, response_text = await notify.dispatch_to_ghl(
            lead_dict, settings.GHL_WEBHOOK_URL, idempotency_key
        )
        result_status = "sent" if ok else "failed"
        if settings.USE_SUPABASE and settings.SUPABASE_DB_URL:
            pool = await db_supabase.init_db_pool(settings.SUPABASE_DB_URL)
            await db_supabase.mark_delivery_result(
                pool,
                delivery_id,
                result_status,
                status_code,
                response_text,
                attempt_inc=1,
            )
        else:
            await asyncio.to_thread(
                dedupe_sqlite.mark_delivery_result,
                delivery_id,
                result_status,
                status_code,
                response_text,
                1,
            )
        logger.info(
            "Dispatch %s for %s status=%s http=%s",
            "sent" if ok else "failed",
            lead.url,
            result_status,
            status_code,
        )
    return lead_id, is_new


async def run_cycle(settings) -> None:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        urls = await fetch_listing_urls(browser, settings)
        logger.info("Collected %d listing urls", len(urls))
        random.shuffle(urls)
        for url in urls:
            lead = await extract_detail(browser, url, settings)
            if not lead:
                continue
            lead_id, is_new = await process_lead(lead, settings)
            if lead_id and is_new:
                logger.info("New private lead stored %s", url)
            await asyncio.sleep(random.uniform(1.0, 2.5))
        await browser.close()


async def main(once: bool) -> None:
    settings = get_settings()
    logger.info("Starting scrape loop once=%s supabase=%s", once, settings.USE_SUPABASE)
    try:
        while True:
            start = now_utc()
            try:
                await run_cycle(settings)
            except Exception as exc:
                logger.exception("Cycle failed: %s", exc)
            duration = (now_utc() - start).total_seconds()
            logger.info("Cycle completed in %.1fs", duration)
            if once:
                break
            await asyncio.sleep(settings.LOOP_SECONDS)
    finally:
        if settings.USE_SUPABASE and settings.SUPABASE_DB_URL:
            await db_supabase.close_db_pool()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape Encuentra24 Panama car listings.")
    parser.add_argument("--once", action="store_true", help="Run a single cycle then exit.")
    args = parser.parse_args()
    asyncio.run(main(args.once))
