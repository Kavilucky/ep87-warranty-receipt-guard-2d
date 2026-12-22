CREATE TABLE IF NOT EXISTS devices (
    id text PRIMARY KEY,
    parent_id text REFERENCES devices(id),
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','active','replaced')),
    name text, name_key text, serial text, serial_key text,
    purchase_date date, warranty_end date, replacement_date date,
    created_at timestamptz NOT NULL DEFAULT now(),
    confirmed_at timestamptz,
    CHECK (id <> parent_id),
    CHECK (state='pending' OR (name IS NOT NULL AND serial IS NOT NULL AND purchase_date IS NOT NULL AND warranty_end IS NOT NULL)),
    CHECK (warranty_end IS NULL OR purchase_date IS NULL OR warranty_end >= purchase_date),
    CHECK (state='pending' OR (parent_id IS NULL)=(replacement_date IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_confirmed_successor ON devices(parent_id) WHERE parent_id IS NOT NULL AND state<>'pending';
CREATE UNIQUE INDEX IF NOT EXISTS unique_confirmed_serial ON devices(name_key,serial_key) WHERE state<>'pending';
CREATE TABLE IF NOT EXISTS documents (
    document_id bigserial PRIMARY KEY,
    device_id text NOT NULL REFERENCES devices(id),
    kind text NOT NULL CHECK(kind IN ('receipt','serial','replacement','repair')),
    photo bytea NOT NULL, sha256 text NOT NULL, ocr jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(device_id,kind,sha256)
);
CREATE TABLE IF NOT EXISTS reminders (
    device_id text REFERENCES devices(id), warranty_end date NOT NULL,
    sent_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(device_id,warranty_end)
);
CREATE TABLE IF NOT EXISTS telegram_cursor (id integer PRIMARY KEY CHECK(id=1),next_offset bigint NOT NULL DEFAULT 0);
INSERT INTO telegram_cursor(id) VALUES(1) ON CONFLICT DO NOTHING;
