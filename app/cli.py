from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import sqlite3

from . import db_supabase, dedupe_sqlite, notify
from .config import get_settings
from .utils import sha256


def _parse_iso(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


async def list_leads(limit: int) -> None:
    settings = get_settings()
    if settings.USE_SUPABASE and settings.SUPABASE_DB_URL:
        pool = await db_supabase.init_db_pool(settings.SUPABASE_DB_URL)
        rows = await pool.fetch(
            """
            SELECT source, title, seller_name, seller_phone, url, is_private_seller, scraped_at
            FROM leads
            ORDER BY scraped_at DESC
            LIMIT $1
            """,
            limit,
        )
        for row in rows:
            print(
                f"[{row['scraped_at']}] {row['source']} | {row['title']} | {row['seller_name']} | {row['seller_phone']} | private={row['is_private_seller']} | {row['url']}"
            )
    else:
        await asyncio.to_thread(_list_leads_sqlite, limit)


def _list_leads_sqlite(limit: int) -> None:
    conn = sqlite3.connect(dedupe_sqlite.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT id, source, title, phone, seller_name, seen_at, payload
            FROM leads
            ORDER BY seen_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        for row in rows:
            payload = json.loads(row["payload"]) if row["payload"] else {}
            print(
                f"[{row['seen_at']}] {row['source']} | {row['title']} | {row['seller_name']} | {row['phone']} | private=True | {payload.get('url')}"
            )
    finally:
        conn.close()


async def retry_failed(window_hours: int = 24) -> None:
    settings = get_settings()
    if not settings.GHL_WEBHOOK_URL:
        print("GHL webhook not configured.")
        return
    cutoff = datetime.now(timezone.utc) - timedelta(hours=window_hours)
    if settings.USE_SUPABASE and settings.SUPABASE_DB_URL:
        pool = await db_supabase.init_db_pool(settings.SUPABASE_DB_URL)
        rows = await pool.fetch(
            """
            SELECT d.id, d.lead_id, d.idempotency_key, l.url, l.title, l.seller_name,
                   l.seller_phone, l.location, l.source, l.dealer_score, l.ml_prob_private, l.price
            FROM deliveries d
            JOIN leads l ON l.id = d.lead_id
            WHERE d.destination = 'ghl-webhook'
              AND d.status = 'failed'
              AND d.updated_at >= now() - INTERVAL '1 hour' * $1
            """,
            window_hours,
        )
        for row in rows:
            payload = {
                "source": row["source"],
                "title": row["title"],
                "seller_name": row["seller_name"],
                "seller_phone": row["seller_phone"],
                "url": row["url"],
                "location": row["location"],
                "dealer_score": row["dealer_score"],
                "ml_prob_private": row["ml_prob_private"],
                "price": row["price"],
            }
            ok, status_code, response_text = await notify.dispatch_to_ghl(
                payload,
                settings.GHL_WEBHOOK_URL,
                row["idempotency_key"] or sha256(f"{row['url']}:{row['seller_phone'] or ''}"),
            )
            status = "sent" if ok else "failed"
            await db_supabase.mark_delivery_result(
                pool,
                row["id"],
                status,
                status_code,
                response_text,
                attempt_inc=1,
            )
            print(f"Retry {row['url']} -> {status} http={status_code}")
    else:
        rows = await asyncio.to_thread(_fetch_failed_sqlite, cutoff)
        for row in rows:
            payload = json.loads(row["payload"] or "{}")
            if not payload:
                continue
            idempotency_key = row["idempotency_key"] or sha256(
                f"{payload.get('url')}:{payload.get('seller_phone') or ''}"
            )
            ok, status_code, response_text = await notify.dispatch_to_ghl(
                payload, settings.GHL_WEBHOOK_URL, idempotency_key
            )
            status = "sent" if ok else "failed"
            await asyncio.to_thread(
                dedupe_sqlite.mark_delivery_result,
                row["id"],
                status,
                status_code,
                response_text,
                1,
            )
            print(f"Retry {payload.get('url')} -> {status} http={status_code}")


def _fetch_failed_sqlite(cutoff: datetime) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(dedupe_sqlite.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT d.id, d.idempotency_key, d.updated_at, d.lead_id, l.payload
            FROM deliveries d
            JOIN leads l ON l.id = d.lead_id
            WHERE d.destination = 'ghl-webhook'
              AND d.status = 'failed'
            """,
        ).fetchall()
        return [
            dict(row)
            for row in rows
            if _parse_iso(row["updated_at"]) >= cutoff
        ]
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="CLI helpers for Encuentra24 scraper")
    sub = parser.add_subparsers(dest="cmd")

    list_parser = sub.add_parser("list", help="List recent leads")
    list_parser.add_argument("--limit", type=int, default=20)

    sub.add_parser("retry-failed", help="Retry failed GHL deliveries in the last 24 hours")

    args = parser.parse_args()

    if args.cmd == "list":
        asyncio.run(list_leads(args.limit))
    elif args.cmd == "retry-failed":
        asyncio.run(retry_failed(24))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
