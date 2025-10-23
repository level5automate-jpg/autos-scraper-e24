from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Tuple
from uuid import uuid4

from .utils import now_utc, sha256

DB_PATH = Path(__file__).resolve().parent / "local.db"

_INITIALIZED = False


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_schema() -> None:
    global _INITIALIZED
    if _INITIALIZED:
        return
    with _get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id TEXT PRIMARY KEY,
                url TEXT UNIQUE,
                title TEXT,
                phone TEXT,
                seller_name TEXT,
                source TEXT,
                payload TEXT,
                seen_at TEXT,
                lead_hash TEXT UNIQUE,
                dispatched INTEGER DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS deliveries (
                id TEXT PRIMARY KEY,
                lead_id TEXT,
                destination TEXT,
                status TEXT,
                http_status INTEGER,
                response_body TEXT,
                attempt_count INTEGER,
                idempotency_key TEXT,
                created_at TEXT,
                updated_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS phone_usage (
                phone TEXT PRIMARY KEY,
                seen INTEGER DEFAULT 0
            )
            """
        )
    _INITIALIZED = True


def upsert_lead(lead: Dict[str, Any]) -> Tuple[str, bool]:
    _ensure_schema()
    phone = lead.get("seller_phone") or ""
    lead_hash = sha256(f"{lead.get('url')}::{phone}")
    now_str = now_utc().isoformat()
    with _get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO leads (id, url, title, phone, seller_name, source, payload, seen_at, lead_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                title=excluded.title,
                phone=excluded.phone,
                seller_name=excluded.seller_name,
                payload=excluded.payload,
                seen_at=excluded.seen_at,
                lead_hash=excluded.lead_hash
            """,
            (
                str(uuid4()),
                lead.get("url"),
                lead.get("title"),
                phone,
                lead.get("seller_name"),
                lead.get("source"),
                json.dumps(lead),
                now_str,
                lead_hash,
            ),
        )
        is_new = cur.rowcount == 1
        if not is_new:
            row = conn.execute("SELECT id FROM leads WHERE url=?", (lead.get("url"),)).fetchone()
            lead_id = row["id"]
        else:
            lead_id = conn.execute("SELECT id FROM leads WHERE url=?", (lead.get("url"),)).fetchone()["id"]
        if phone:
            conn.execute(
                """
                INSERT INTO phone_usage (phone, seen)
                VALUES (?, 1)
                ON CONFLICT(phone) DO UPDATE SET seen=phone_usage.seen + 1
                """,
                (phone,),
            )
    return lead_id, is_new


def get_phone_usage_count(phone: str, days: int = 14) -> int:
    if not phone:
        return 0
    _ensure_schema()
    cutoff = (now_utc() - timedelta(days=days)).isoformat()
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) as count FROM leads WHERE phone = ? AND seen_at >= ?",
            (phone, cutoff),
        ).fetchone()
        return int(row["count"]) if row else 0


def create_delivery_record(lead_id: str, idempotency_key: str, destination: str = "ghl-webhook") -> str:
    _ensure_schema()
    delivery_id = str(uuid4())
    now_str = now_utc().isoformat()
    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO deliveries (id, lead_id, destination, status, http_status, response_body, attempt_count, idempotency_key, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                delivery_id,
                lead_id,
                destination,
                "queued",
                None,
                None,
                0,
                idempotency_key,
                now_str,
                now_str,
            ),
        )
    return delivery_id


def mark_delivery_result(
    delivery_id: str, status: str, http_status: int | None, response_text: str | None, attempt_inc: int = 1
) -> None:
    _ensure_schema()
    now_str = now_utc().isoformat()
    with _get_conn() as conn:
        conn.execute(
            """
            UPDATE deliveries
            SET status = ?,
                http_status = ?,
                response_body = ?,
                attempt_count = attempt_count + ?,
                updated_at = ?
            WHERE id = ?
            """,
            (status, http_status, response_text, attempt_inc, now_str, delivery_id),
        )
