from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from typing import Any, Dict, Optional
from uuid import uuid4

import asyncpg

from .utils import now_utc

_pool: asyncpg.Pool | None = None
_pool_lock = asyncio.Lock()


async def init_db_pool(dsn: str) -> asyncpg.Pool:
    global _pool
    if _pool:
        return _pool
    async with _pool_lock:
        if not _pool:
            _pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5)
    return _pool  # type: ignore[return-value]


async def close_db_pool() -> None:
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


async def upsert_lead(pool: asyncpg.Pool, lead: Dict[str, Any]) -> str:
    raw_json = json.dumps(lead.get("raw") or {})
    ml_prob = lead.get("ml_prob_private")
    sql = """
        INSERT INTO leads (
            source, title, brand, model, year, price, url, location, seller_id, seller_name,
            seller_profile_url, seller_is_page, seller_category, seller_phone, phone,
            dealer_score, ml_prob_private, is_private_seller, scraped_at, raw
        )
        VALUES (
            $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,
            $11,$12,$13,$14,$15,
            $16,$17,$18, now(), $19
        )
        ON CONFLICT (url) DO UPDATE SET
            price = EXCLUDED.price,
            seller_phone = EXCLUDED.seller_phone,
            dealer_score = EXCLUDED.dealer_score,
            ml_prob_private = EXCLUDED.ml_prob_private,
            is_private_seller = EXCLUDED.is_private_seller,
            raw = EXCLUDED.raw,
            scraped_at = now()
        RETURNING id
    """
    phone_norm = lead.get("phone")
    record = await pool.fetchrow(
        sql,
        lead.get("source"),
        lead.get("title"),
        lead.get("brand"),
        lead.get("model"),
        lead.get("year"),
        lead.get("price"),
        lead.get("url"),
        lead.get("location"),
        lead.get("seller_id"),
        lead.get("seller_name"),
        lead.get("seller_profile_url"),
        lead.get("seller_is_page"),
        lead.get("seller_category"),
        lead.get("seller_phone"),
        phone_norm,
        lead.get("dealer_score"),
        ml_prob,
        lead.get("is_private_seller"),
        raw_json,
    )
    return str(record["id"])


async def get_phone_usage_count(pool: asyncpg.Pool, phone: str, days: int = 14) -> int:
    if not phone:
        return 0
    sql = """
        SELECT COUNT(*) AS count
        FROM leads
        WHERE seller_phone = $1
          AND scraped_at >= now() - INTERVAL '1 day' * $2
    """
    record = await pool.fetchrow(sql, phone, days)
    return int(record["count"]) if record else 0


async def create_delivery_record(pool: asyncpg.Pool, lead_id: str, idempotency_key: str, destination: str = "ghl-webhook") -> str:
    delivery_id = str(uuid4())
    sql = """
        INSERT INTO deliveries (id, lead_id, destination, status, attempt_count, idempotency_key)
        VALUES ($1, $2, $3, 'queued', 0, $4)
        RETURNING id
    """
    record = await pool.fetchrow(sql, delivery_id, lead_id, destination, idempotency_key)
    return str(record["id"])


async def mark_delivery_result(
    pool: asyncpg.Pool,
    delivery_id: str,
    status: str,
    http_status: Optional[int],
    response_text: Optional[str],
    attempt_inc: int = 1,
) -> None:
    sql = """
        UPDATE deliveries
        SET status = $2,
            http_status = $3,
            response_body = $4,
            attempt_count = attempt_count + $5,
            updated_at = now()
        WHERE id = $1
    """
    await pool.execute(sql, delivery_id, status, http_status, response_text, attempt_inc)
