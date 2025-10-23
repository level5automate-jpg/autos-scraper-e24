from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional, Tuple

import httpx


async def dispatch_to_ghl(
    lead: Dict[str, Any], webhook_url: str, idempotency_key: str
) -> Tuple[bool, Optional[int], Optional[str]]:
    payload = {
        "idempotency_key": idempotency_key,
        "source": lead.get("source"),
        "title": lead.get("title"),
        "price": lead.get("price"),
        "listing_url": lead.get("url"),
        "seller_name": lead.get("seller_name"),
        "seller_phone": lead.get("seller_phone"),
        "location": lead.get("location"),
        "ml_prob_private": lead.get("ml_prob_private"),
        "dealer_score": lead.get("dealer_score"),
        "tags": ["E24", "PersonaNatural", "AutosPanama"],
    }
    timeouts = [0.5, 2.0, 5.0]
    last_error: Optional[str] = None
    async with httpx.AsyncClient(timeout=10.0) as client:
        for attempt, delay in enumerate(timeouts, start=1):
            try:
                response = await client.post(webhook_url, json=payload)
                if response.status_code < 500:
                    return 200 <= response.status_code < 300, response.status_code, response.text
            except httpx.HTTPError as exc:
                last_error = str(exc)
            await asyncio.sleep(delay)
    return False, None, last_error
