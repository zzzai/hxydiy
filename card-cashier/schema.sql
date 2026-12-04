PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT OR IGNORE INTO settings VALUES ('mode','pending');
CREATE TABLE IF NOT EXISTS imports (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), digest TEXT NOT NULL, loaded_at TEXT NOT NULL,
    source_rows INTEGER NOT NULL, accepted INTEGER NOT NULL, excluded INTEGER NOT NULL, opening_sum INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('cashier','admin')), active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY, staff_id INTEGER NOT NULL REFERENCES staff(id), csrf TEXT NOT NULL, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS login_limits (bucket TEXT PRIMARY KEY, failures INTEGER NOT NULL, until_time INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY, lookup TEXT NOT NULL UNIQUE, tail TEXT NOT NULL, holder TEXT NOT NULL,
    phone_tail TEXT NOT NULL, expiry TEXT NOT NULL, opening INTEGER NOT NULL CHECK(typeof(opening)='integer' AND opening>=0),
    tier TEXT NOT NULL CHECK(tier='尊享卡'), card_type TEXT NOT NULL CHECK(card_type='储值消费卡'),
    is_primary INTEGER NOT NULL CHECK(is_primary=1)
);
CREATE TABLE IF NOT EXISTS debits (
    id INTEGER PRIMARY KEY, card_id INTEGER NOT NULL REFERENCES cards(id), staff_id INTEGER NOT NULL REFERENCES staff(id),
    root_id INTEGER REFERENCES debits(id), request_key TEXT NOT NULL UNIQUE, fingerprint TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK(typeof(amount)='integer' AND amount>0),
    before_amount INTEGER NOT NULL, after_amount INTEGER NOT NULL CHECK(after_amount>=0 AND after_amount=before_amount-amount),
    lines TEXT NOT NULL, created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS debit_card ON debits(card_id,id);
CREATE TABLE IF NOT EXISTS closed_orders (
    staff_id INTEGER NOT NULL REFERENCES staff(id), request_key TEXT NOT NULL, closed_at TEXT NOT NULL,
    PRIMARY KEY(staff_id,request_key)
);
CREATE TABLE IF NOT EXISTS card_profiles (
    card_id INTEGER PRIMARY KEY REFERENCES cards(id), encrypted BLOB NOT NULL
);
CREATE TRIGGER IF NOT EXISTS profile_no_update BEFORE UPDATE ON card_profiles BEGIN SELECT RAISE(ABORT,'immutable profile'); END;
CREATE TRIGGER IF NOT EXISTS profile_no_delete BEFORE DELETE ON card_profiles BEGIN SELECT RAISE(ABORT,'immutable profile'); END;
CREATE TABLE IF NOT EXISTS card_phones (
    card_id INTEGER PRIMARY KEY REFERENCES cards(id), phone_hash TEXT NOT NULL,
    tail TEXT NOT NULL, encrypted BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS phone_lookup ON card_phones(phone_hash);
CREATE TABLE IF NOT EXISTS sms_challenges (
    id TEXT PRIMARY KEY, staff_id INTEGER NOT NULL REFERENCES staff(id), card_id INTEGER NOT NULL REFERENCES cards(id),
    phone_hash TEXT NOT NULL, debit_key TEXT NOT NULL, fingerprint TEXT NOT NULL, amount INTEGER NOT NULL,
    proof TEXT NOT NULL, created INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN ('sending','sent','failed','used','replaced'))
);
CREATE INDEX IF NOT EXISTS sms_phone_time ON sms_challenges(phone_hash,created);
CREATE INDEX IF NOT EXISTS sms_staff_time ON sms_challenges(staff_id,created);
CREATE INDEX IF NOT EXISTS sms_order ON sms_challenges(debit_key);
CREATE TRIGGER IF NOT EXISTS debit_requires_sms BEFORE INSERT ON debits BEGIN
    SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM sms_challenges WHERE debit_key=NEW.request_key
        AND staff_id=NEW.staff_id AND card_id=NEW.card_id AND amount=NEW.amount AND status='used')
        THEN RAISE(ABORT,'verified SMS required for debit') END;
END;
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY, debit_id INTEGER NOT NULL REFERENCES debits(id), requester INTEGER NOT NULL REFERENCES staff(id),
    reason TEXT NOT NULL, proposed TEXT NOT NULL, proposed_total INTEGER NOT NULL, previous_total INTEGER NOT NULL,
    created TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','recorded')),
    reviewer INTEGER REFERENCES staff(id), decided TEXT, note TEXT, extra_debit INTEGER UNIQUE REFERENCES debits(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON requests(debit_id) WHERE status='pending';
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, ref TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS debit_consistency BEFORE INSERT ON debits BEGIN
    SELECT CASE WHEN (SELECT value FROM settings WHERE name='mode')!='exclusive'
        OR NEW.before_amount != (SELECT opening-COALESCE((SELECT SUM(amount) FROM debits WHERE card_id=c.id),0)
                                 FROM cards c WHERE id=NEW.card_id)
        THEN RAISE(ABORT,'invalid debit state') END;
END;
CREATE TRIGGER IF NOT EXISTS debit_no_update BEFORE UPDATE ON debits BEGIN SELECT RAISE(ABORT,'immutable debit'); END;
CREATE TRIGGER IF NOT EXISTS debit_no_delete BEFORE DELETE ON debits BEGIN SELECT RAISE(ABORT,'immutable debit'); END;
CREATE TRIGGER IF NOT EXISTS card_no_update BEFORE UPDATE ON cards BEGIN SELECT RAISE(ABORT,'immutable opening'); END;
CREATE TRIGGER IF NOT EXISTS card_no_delete BEFORE DELETE ON cards BEGIN SELECT RAISE(ABORT,'immutable opening'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT,'immutable audit'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT,'immutable audit'); END;
