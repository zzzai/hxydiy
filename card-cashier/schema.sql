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
