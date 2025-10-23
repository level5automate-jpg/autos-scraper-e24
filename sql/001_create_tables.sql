create extension if not exists "pgcrypto";

CREATE TABLE IF NOT EXISTS leads (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source text NOT NULL,
  title text,
  brand text,
  model text,
  year smallint,
  price numeric,
  url text UNIQUE,
  location text,
  seller_id text,
  seller_name text,
  seller_profile_url text,
  seller_is_page boolean,
  seller_category text,
  seller_phone text,
  phone text,
  dealer_score int DEFAULT 0,
  ml_prob_private numeric,
  is_private_seller boolean,
  scraped_at timestamptz DEFAULT now(),
  first_seen timestamptz DEFAULT now(),
  raw jsonb
);

CREATE TABLE IF NOT EXISTS lead_labels (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  lead_id uuid REFERENCES leads(id) ON DELETE CASCADE,
  label boolean NOT NULL,
  labeled_by text,
  labeled_at timestamptz DEFAULT now()
);

CREATE TABLE IF NOT EXISTS seller_overrides (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id text,
  seller_phone text,
  force_private boolean,
  note text
);

CREATE TABLE IF NOT EXISTS deliveries (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  lead_id uuid REFERENCES leads(id) ON DELETE CASCADE,
  destination text NOT NULL,
  status text NOT NULL,
  http_status int,
  response_body text,
  attempt_count int DEFAULT 0,
  idempotency_key text,
  created_at timestamptz DEFAULT now(),
  updated_at timestamptz DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_leads_seller_phone ON leads (seller_phone);
CREATE INDEX IF NOT EXISTS idx_leads_source_scraped ON leads (source, scraped_at);
