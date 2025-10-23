# Autos Scraper

Scrapes Encuentra24 (Panama) car listings, filters private sellers (rules + ML), dedupes, stores in Supabase (or local SQLite), and optionally dispatches to a GoHighLevel webhook with idempotency. Runs in a simple loop every `LOOP_SECONDS` seconds (default 600s).

## Install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install
cp .env.example .env  # fill SUPABASE_DB_URL and/or GHL_WEBHOOK_URL if desired
```

## Run

- Loop: `bash ./run.sh`
- Single cycle: `python -m app.scrape_e24 --once`

## Database

- If `SUPABASE_DB_URL` is set, run `sql/001_create_tables.sql` in the Supabase SQL Editor, then the app writes to Postgres.
- If `SUPABASE_DB_URL` is empty, it uses local SQLite at `app/local.db`.

## CLI Helpers

- `python -m app.cli list --limit 20`
- `python -m app.cli retry-failed`

## Notes

- Selectors may need minor tweaks if Encuentra24 changes the DOM. We provide fallbacks.
- Phone normalization to E.164 for Panama (`+507`) via `phonenumbers`.
- Dealer detection = hard flags + score; gray cases go to a tiny LogisticRegression (pre-initialized). You can later retrain with labeled data.
- GoHighLevel dispatch is idempotent using a SHA-256 hash of `(url + phone)` and retries with backoff.
