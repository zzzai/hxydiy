PRAGMA journal_mode=WAL;
BEGIN IMMEDIATE;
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
CREATE TABLE IF NOT EXISTS gift_openings (
    card_id INTEGER PRIMARY KEY REFERENCES card_profiles(card_id),
    opening INTEGER NOT NULL CHECK(typeof(opening)='integer' AND opening>=0)
);
CREATE TABLE IF NOT EXISTS gift_tenders (
    order_key TEXT PRIMARY KEY REFERENCES debits(request_key) DEFERRABLE INITIALLY DEFERRED,
    card_id INTEGER NOT NULL REFERENCES gift_openings(card_id),
    external_paid INTEGER NOT NULL CHECK(typeof(external_paid)='integer' AND external_paid>=0),
    note TEXT NOT NULL CHECK(note='店长知悉')
);
CREATE INDEX IF NOT EXISTS gift_usage ON gift_tenders(card_id);
CREATE VIEW IF NOT EXISTS gift_balances AS
    SELECT g.card_id,g.opening,g.opening-COALESCE((SELECT SUM(d.amount) FROM gift_tenders t
        JOIN debits d ON d.request_key=t.order_key WHERE t.card_id=g.card_id),0) AS available FROM gift_openings g;
CREATE VIEW IF NOT EXISTS principal_balances AS
    SELECT c.id,c.opening-COALESCE((SELECT SUM(d.amount) FROM debits d WHERE d.card_id=c.id
        AND NOT EXISTS(SELECT 1 FROM gift_tenders t WHERE t.order_key=d.request_key)),0) AS available FROM cards c;
CREATE TRIGGER IF NOT EXISTS gift_opening_no_update BEFORE UPDATE ON gift_openings BEGIN SELECT RAISE(ABORT,'immutable promotional opening'); END;
CREATE TRIGGER IF NOT EXISTS gift_opening_no_delete BEFORE DELETE ON gift_openings BEGIN SELECT RAISE(ABORT,'immutable promotional opening'); END;
CREATE TRIGGER IF NOT EXISTS gift_tender_check BEFORE INSERT ON gift_tenders
WHEN EXISTS(SELECT 1 FROM debits WHERE request_key=NEW.order_key)
BEGIN SELECT RAISE(ABORT,'cannot change a posted funding source'); END;
CREATE TRIGGER IF NOT EXISTS gift_tender_no_update BEFORE UPDATE ON gift_tenders BEGIN SELECT RAISE(ABORT,'immutable gift tender'); END;
CREATE TRIGGER IF NOT EXISTS gift_tender_no_delete BEFORE DELETE ON gift_tenders BEGIN SELECT RAISE(ABORT,'immutable gift tender'); END;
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
CREATE TABLE IF NOT EXISTS card_phone_reviews (
    card_id INTEGER PRIMARY KEY REFERENCES cards(id),
    status TEXT NOT NULL CHECK(status IN ('unique','shared','short','missing')),
    phone_hash TEXT, encrypted BLOB,
    CHECK((status IN ('unique','shared') AND phone_hash IS NOT NULL AND encrypted IS NOT NULL) OR
          (status IN ('short','missing') AND phone_hash IS NULL AND encrypted IS NULL))
);
CREATE INDEX IF NOT EXISTS reviewed_phone_lookup ON card_phone_reviews(phone_hash);
CREATE TABLE IF NOT EXISTS member_claims (
    id INTEGER PRIMARY KEY, claim_key TEXT NOT NULL UNIQUE, card_id INTEGER NOT NULL REFERENCES cards(id),
    requester INTEGER NOT NULL REFERENCES staff(id), created TEXT NOT NULL, basis TEXT NOT NULL, evidence TEXT NOT NULL,
    method TEXT NOT NULL CHECK(method IN ('sms','pin','inquiry')),
    phone_hash TEXT, tail TEXT, encrypted BLOB, pin_hash TEXT,
    status TEXT NOT NULL CHECK(status IN ('pending','active','rejected','withdrawn','resolved','retired')),
    reviewer INTEGER REFERENCES staff(id), decided TEXT, note TEXT,
    CHECK((method='sms' AND phone_hash IS NOT NULL AND tail IS NOT NULL AND encrypted IS NOT NULL AND pin_hash IS NULL)
       OR (method='pin' AND pin_hash IS NOT NULL AND phone_hash IS NULL AND encrypted IS NULL AND tail IS NULL)
       OR (method='inquiry' AND pin_hash IS NULL AND phone_hash IS NULL AND encrypted IS NULL AND tail IS NULL AND status!='active'))
);
CREATE UNIQUE INDEX IF NOT EXISTS active_member_claim ON member_claims(card_id) WHERE status='active';
CREATE UNIQUE INDEX IF NOT EXISTS active_claim_phone ON member_claims(phone_hash) WHERE status='active' AND method='sms';
CREATE INDEX IF NOT EXISTS member_claim_queue ON member_claims(card_id,status,id);
CREATE TABLE IF NOT EXISTS claim_revocations (
    claim_id INTEGER PRIMARY KEY REFERENCES member_claims(id), dispute_id INTEGER NOT NULL UNIQUE REFERENCES member_claims(id),
    actor INTEGER NOT NULL REFERENCES staff(id), decided TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS credential_recoveries (
    case_id INTEGER PRIMARY KEY REFERENCES member_claims(id), card_id INTEGER NOT NULL REFERENCES cards(id),
    cashier_id INTEGER NOT NULL REFERENCES staff(id), proof_kind TEXT NOT NULL CHECK(proof_kind IN ('named_card','records')),
    old_phone_hash TEXT, completed_claim INTEGER UNIQUE REFERENCES member_claims(id)
);
CREATE TRIGGER IF NOT EXISTS recovery_no_delete BEFORE DELETE ON credential_recoveries
BEGIN SELECT RAISE(ABORT,'immutable credential recovery'); END;
CREATE TRIGGER IF NOT EXISTS recovery_changes BEFORE UPDATE ON credential_recoveries
WHEN OLD.completed_claim IS NOT NULL OR NEW.case_id!=OLD.case_id OR NEW.card_id!=OLD.card_id
  OR NEW.proof_kind!=OLD.proof_kind OR NEW.old_phone_hash IS NOT OLD.old_phone_hash
  OR (NEW.completed_claim IS NOT NULL AND (NEW.cashier_id!=OLD.cashier_id OR NOT EXISTS(
      SELECT 1 FROM member_claims c WHERE c.id=NEW.completed_claim AND c.card_id=NEW.card_id
      AND c.requester=NEW.cashier_id AND c.basis='replacement' AND c.status='active')))
BEGIN SELECT RAISE(ABORT,'invalid credential recovery transition'); END;
CREATE UNIQUE INDEX IF NOT EXISTS one_open_recovery ON credential_recoveries(card_id) WHERE completed_claim IS NULL;
DROP VIEW IF EXISTS payment_phones;
CREATE VIEW payment_phones AS
    SELECT c.card_id,c.phone_hash,c.tail,c.encrypted FROM member_claims c WHERE c.status='active' AND c.method='sms'
      AND NOT EXISTS(SELECT 1 FROM card_phones x WHERE x.phone_hash=c.phone_hash AND x.card_id!=c.card_id)
      AND NOT EXISTS(SELECT 1 FROM card_phone_reviews r WHERE r.status='shared' AND r.phone_hash=c.phone_hash)
    UNION ALL SELECT p.card_id,p.phone_hash,p.tail,p.encrypted FROM card_phones p
    WHERE NOT EXISTS(SELECT 1 FROM member_claims c WHERE c.card_id=p.card_id AND c.status='active')
      AND NOT EXISTS(SELECT 1 FROM credential_recoveries k WHERE k.card_id=p.card_id)
      AND NOT EXISTS(SELECT 1 FROM card_phones x WHERE x.phone_hash=p.phone_hash AND x.card_id!=p.card_id)
      AND NOT EXISTS(SELECT 1 FROM card_phone_reviews r WHERE r.status='shared' AND r.phone_hash=p.phone_hash)
      AND NOT EXISTS(SELECT 1 FROM member_claims x WHERE x.status='active' AND x.phone_hash=p.phone_hash AND x.card_id!=p.card_id);
CREATE TABLE IF NOT EXISTS pin_authorizations (
    order_key TEXT PRIMARY KEY, claim_id INTEGER NOT NULL REFERENCES member_claims(id),
    staff_id INTEGER NOT NULL REFERENCES staff(id), fingerprint TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>0)
);
CREATE TRIGGER IF NOT EXISTS pin_proof_no_update BEFORE UPDATE ON pin_authorizations BEGIN SELECT RAISE(ABORT,'immutable payment proof'); END;
CREATE TRIGGER IF NOT EXISTS pin_proof_no_delete BEFORE DELETE ON pin_authorizations BEGIN SELECT RAISE(ABORT,'immutable payment proof'); END;
CREATE TRIGGER IF NOT EXISTS revocation_no_update BEFORE UPDATE ON claim_revocations BEGIN SELECT RAISE(ABORT,'immutable revocation'); END;
CREATE TRIGGER IF NOT EXISTS revocation_no_delete BEFORE DELETE ON claim_revocations BEGIN SELECT RAISE(ABORT,'immutable revocation'); END;
CREATE TRIGGER IF NOT EXISTS imported_phone_independent BEFORE INSERT ON card_phones
WHEN EXISTS(SELECT 1 FROM card_phones WHERE phone_hash=NEW.phone_hash AND card_id!=NEW.card_id)
  OR EXISTS(SELECT 1 FROM member_claims WHERE status='active' AND phone_hash=NEW.phone_hash AND card_id!=NEW.card_id)
  OR EXISTS(SELECT 1 FROM card_phone_reviews WHERE status='shared' AND phone_hash=NEW.phone_hash)
BEGIN SELECT RAISE(ABORT,'payment phone must be independent'); END;
CREATE TRIGGER IF NOT EXISTS claimed_phone_independent_insert BEFORE INSERT ON member_claims
WHEN NEW.status='active' AND NEW.method='sms' AND (
  EXISTS(SELECT 1 FROM card_phones WHERE phone_hash=NEW.phone_hash AND card_id!=NEW.card_id)
  OR EXISTS(SELECT 1 FROM card_phone_reviews WHERE phone_hash=NEW.phone_hash AND (status='shared' OR card_id!=NEW.card_id)))
BEGIN SELECT RAISE(ABORT,'payment phone must be independent'); END;
CREATE TRIGGER IF NOT EXISTS claimed_phone_independent_update BEFORE UPDATE OF status ON member_claims
WHEN NEW.status='active' AND NEW.method='sms' AND (
  EXISTS(SELECT 1 FROM card_phones WHERE phone_hash=NEW.phone_hash AND card_id!=NEW.card_id)
  OR EXISTS(SELECT 1 FROM card_phone_reviews WHERE phone_hash=NEW.phone_hash AND (status='shared' OR card_id!=NEW.card_id)))
BEGIN SELECT RAISE(ABORT,'payment phone must be independent'); END;
DROP TRIGGER IF EXISTS claim_identity_immutable;
CREATE TRIGGER claim_identity_immutable BEFORE UPDATE ON member_claims
WHEN NOT (OLD.status='pending' AND NEW.status IN ('active','rejected','withdrawn','resolved')
          AND NEW.reviewer IS NOT NULL AND NEW.decided IS NOT NULL AND NEW.note IS NOT NULL
       OR OLD.status='active' AND NEW.status='retired' AND NEW.reviewer IS OLD.reviewer
          AND NEW.decided IS OLD.decided AND NEW.note IS OLD.note AND EXISTS (
            SELECT 1 FROM claim_revocations v JOIN member_claims d ON d.id=v.dispute_id JOIN staff s ON s.id=v.actor
            WHERE v.claim_id=OLD.id AND d.card_id=OLD.card_id AND d.status='pending' AND d.basis IN ('dispute','phone_issue')
            AND s.role='admin' AND s.active=1 AND d.requester!=s.id))
    OR NEW.id!=OLD.id OR NEW.claim_key!=OLD.claim_key
    OR NEW.requester!=OLD.requester OR NEW.card_id!=OLD.card_id OR NEW.created!=OLD.created
    OR NEW.basis!=OLD.basis OR NEW.evidence!=OLD.evidence OR NEW.method!=OLD.method
    OR NEW.phone_hash IS NOT OLD.phone_hash OR NEW.tail IS NOT OLD.tail OR NEW.encrypted IS NOT OLD.encrypted
    OR NEW.pin_hash IS NOT OLD.pin_hash
BEGIN SELECT RAISE(ABORT,'immutable member claim'); END;
CREATE TRIGGER IF NOT EXISTS claim_no_delete BEFORE DELETE ON member_claims BEGIN SELECT RAISE(ABORT,'immutable member claim'); END;
CREATE TABLE IF NOT EXISTS sms_challenges (
    id TEXT PRIMARY KEY, staff_id INTEGER NOT NULL REFERENCES staff(id), card_id INTEGER NOT NULL REFERENCES cards(id),
    phone_hash TEXT NOT NULL, debit_key TEXT NOT NULL, fingerprint TEXT NOT NULL, amount INTEGER NOT NULL,
    proof TEXT NOT NULL, created INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN ('sending','sent','failed','used','replaced'))
);
CREATE INDEX IF NOT EXISTS sms_phone_time ON sms_challenges(phone_hash,created);
CREATE INDEX IF NOT EXISTS sms_staff_time ON sms_challenges(staff_id,created);
CREATE INDEX IF NOT EXISTS sms_order ON sms_challenges(debit_key);
CREATE TABLE IF NOT EXISTS sms_dispatches (
    challenge TEXT PRIMARY KEY REFERENCES sms_challenges(id) ON DELETE CASCADE, business_id TEXT NOT NULL,
    phone BLOB NOT NULL, delivery TEXT NOT NULL DEFAULT 'waiting' CHECK(delivery IN ('waiting','delivered','failed')),
    checked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS manual_sales (
    id INTEGER PRIMARY KEY, order_key TEXT NOT NULL UNIQUE, card_id INTEGER NOT NULL REFERENCES cards(id),
    requester INTEGER NOT NULL REFERENCES staff(id), created TEXT NOT NULL, fingerprint TEXT NOT NULL,
    lines TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>0), before_amount INTEGER NOT NULL CHECK(before_amount>=amount),
    evidence_type TEXT NOT NULL CHECK(evidence_type IN ('enrollment','topup','named_card')),
    evidence_ref TEXT NOT NULL CHECK(length(trim(evidence_ref)) BETWEEN 2 AND 160),
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','withdrawn','stale')),
    reviewer INTEGER REFERENCES staff(id), decided TEXT, note TEXT,
    CHECK((status='pending' AND reviewer IS NULL AND decided IS NULL AND note IS NULL) OR
          (status!='pending' AND reviewer IS NOT NULL AND decided IS NOT NULL AND note IS NOT NULL)),
    CHECK(status!='approved' OR reviewer!=requester)
);
CREATE UNIQUE INDEX IF NOT EXISTS manual_pending_card ON manual_sales(card_id) WHERE status='pending';
CREATE INDEX IF NOT EXISTS manual_requester ON manual_sales(requester,id);
CREATE TRIGGER IF NOT EXISTS manual_final_once BEFORE UPDATE ON manual_sales
WHEN OLD.status!='pending' OR NEW.status='pending' OR NEW.id!=OLD.id OR NEW.order_key!=OLD.order_key
    OR NEW.card_id!=OLD.card_id OR NEW.requester!=OLD.requester OR NEW.created!=OLD.created
    OR NEW.fingerprint!=OLD.fingerprint OR NEW.lines!=OLD.lines OR NEW.amount!=OLD.amount
    OR NEW.before_amount!=OLD.before_amount OR NEW.evidence_type!=OLD.evidence_type OR NEW.evidence_ref!=OLD.evidence_ref
BEGIN SELECT RAISE(ABORT,'immutable manual request'); END;
CREATE TRIGGER IF NOT EXISTS manual_no_delete BEFORE DELETE ON manual_sales BEGIN SELECT RAISE(ABORT,'immutable manual request'); END;
CREATE TABLE IF NOT EXISTS manual_debits (
    id INTEGER PRIMARY KEY, order_key TEXT NOT NULL UNIQUE,
    card_id INTEGER NOT NULL REFERENCES cards(id),
    admin_id INTEGER NOT NULL REFERENCES staff(id),
    created TEXT NOT NULL, fingerprint TEXT NOT NULL, lines TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK(amount>0),
    before_amount INTEGER NOT NULL CHECK(before_amount>=amount),
    evidence_type TEXT NOT NULL CHECK(evidence_type IN ('signed_receipt','store_order','manager_handover')),
    evidence_ref TEXT NOT NULL CHECK(length(trim(evidence_ref)) BETWEEN 2 AND 160),
    reason TEXT NOT NULL CHECK(length(trim(reason)) BETWEEN 2 AND 240)
);
CREATE INDEX IF NOT EXISTS manual_debit_card ON manual_debits(card_id,id);
CREATE TRIGGER IF NOT EXISTS manual_debit_immutable BEFORE UPDATE ON manual_debits
BEGIN SELECT RAISE(ABORT,'immutable manual debit'); END;
CREATE TRIGGER IF NOT EXISTS manual_debit_no_delete BEFORE DELETE ON manual_debits
BEGIN SELECT RAISE(ABORT,'immutable manual debit'); END;
CREATE TABLE IF NOT EXISTS manual_debit_meta (
    order_key TEXT PRIMARY KEY REFERENCES manual_debits(order_key),
    bill_no TEXT NOT NULL DEFAULT '',
    hand_tag TEXT NOT NULL DEFAULT '',
    room TEXT NOT NULL DEFAULT '',
    technician TEXT NOT NULL DEFAULT '',
    payment_label TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER IF NOT EXISTS manual_debit_meta_immutable BEFORE UPDATE ON manual_debit_meta
BEGIN SELECT RAISE(ABORT,'immutable manual debit metadata'); END;
CREATE TRIGGER IF NOT EXISTS manual_debit_meta_no_delete BEFORE DELETE ON manual_debit_meta
BEGIN SELECT RAISE(ABORT,'immutable manual debit metadata'); END;
CREATE TABLE IF NOT EXISTS receipt_scans (
    order_key TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL,
    mime TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipt_objects (
    order_key TEXT PRIMARY KEY REFERENCES receipt_scans(order_key) ON DELETE CASCADE,
    object_key TEXT NOT NULL,
    created TEXT NOT NULL
);
DROP TRIGGER IF EXISTS debit_requires_sms;
DROP TRIGGER IF EXISTS debit_requires_authorization;
DROP TRIGGER IF EXISTS debit_requires_member_proof;
CREATE TRIGGER IF NOT EXISTS debit_requires_member_proof BEFORE INSERT ON debits BEGIN
    SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM sms_challenges WHERE debit_key=NEW.request_key AND fingerprint=NEW.fingerprint
        AND staff_id=NEW.staff_id AND card_id=NEW.card_id AND amount=NEW.amount AND status='used')
        AND NOT EXISTS (SELECT 1 FROM pin_authorizations p JOIN member_claims c ON c.id=p.claim_id
            WHERE c.card_id=NEW.card_id AND c.status='active' AND c.method='pin' AND p.order_key=NEW.request_key
            AND p.staff_id=NEW.staff_id AND p.fingerprint=NEW.fingerprint AND p.amount=NEW.amount)
        AND NOT EXISTS (SELECT 1 FROM manual_sales m JOIN staff a ON a.id=m.reviewer AND a.role='admin' AND a.active=1
            JOIN staff s ON s.id=m.requester AND s.role='cashier' AND s.active=1
            WHERE NEW.root_id IS NULL AND m.status='approved' AND m.order_key=NEW.request_key AND m.requester=NEW.staff_id
            AND m.card_id=NEW.card_id AND m.fingerprint=NEW.fingerprint AND m.lines=NEW.lines
            AND m.amount=NEW.amount AND m.before_amount=NEW.before_amount
            AND NOT EXISTS (SELECT 1 FROM card_phones WHERE card_id=NEW.card_id)
            AND NOT EXISTS (SELECT 1 FROM member_claims WHERE card_id=NEW.card_id AND status IN ('active','pending')))
        AND NOT EXISTS (SELECT 1 FROM manual_debits md JOIN staff a ON a.id=md.admin_id
            AND a.active=1
            WHERE NEW.root_id IS NULL AND md.order_key=NEW.request_key AND md.admin_id=NEW.staff_id
            AND md.card_id=NEW.card_id AND md.fingerprint=NEW.fingerprint AND md.lines=NEW.lines
            AND md.amount=NEW.amount AND md.before_amount=NEW.before_amount)
        THEN RAISE(ABORT,'verified SMS, PIN or reviewed legacy sale required for debit') END;
END;
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY, debit_id INTEGER NOT NULL REFERENCES debits(id), requester INTEGER NOT NULL REFERENCES staff(id),
    reason TEXT NOT NULL, proposed TEXT NOT NULL, proposed_total INTEGER NOT NULL, previous_total INTEGER NOT NULL,
    created TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','recorded')),
    reviewer INTEGER REFERENCES staff(id), decided TEXT, note TEXT, extra_debit INTEGER UNIQUE REFERENCES debits(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON requests(debit_id) WHERE status='pending';
CREATE TABLE IF NOT EXISTS credits (
    id INTEGER PRIMARY KEY,
    card_id INTEGER NOT NULL REFERENCES cards(id),
    debit_id INTEGER NOT NULL REFERENCES debits(id),
    request_id INTEGER NOT NULL UNIQUE REFERENCES requests(id),
    staff_id INTEGER NOT NULL REFERENCES staff(id),
    amount INTEGER NOT NULL CHECK(typeof(amount)='integer' AND amount>0),
    funding TEXT NOT NULL CHECK(funding IN ('principal','gift')),
    created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS credit_card ON credits(card_id,id);
CREATE TRIGGER IF NOT EXISTS credit_no_update BEFORE UPDATE ON credits BEGIN SELECT RAISE(ABORT,'immutable credit'); END;
CREATE TRIGGER IF NOT EXISTS credit_no_delete BEFORE DELETE ON credits BEGIN SELECT RAISE(ABORT,'immutable credit'); END;
DROP VIEW IF EXISTS gift_balances;
DROP VIEW IF EXISTS principal_balances;
CREATE VIEW gift_balances AS
    SELECT g.card_id,g.opening,g.opening-COALESCE((SELECT SUM(d.amount) FROM gift_tenders t
        JOIN debits d ON d.request_key=t.order_key WHERE t.card_id=g.card_id),0)
        +COALESCE((SELECT SUM(c.amount) FROM credits c WHERE c.card_id=g.card_id AND c.funding='gift'),0) AS available
    FROM gift_openings g;
CREATE VIEW principal_balances AS
    SELECT c.id,c.opening-COALESCE((SELECT SUM(d.amount) FROM debits d WHERE d.card_id=c.id
        AND NOT EXISTS(SELECT 1 FROM gift_tenders t WHERE t.order_key=d.request_key)),0)
        +COALESCE((SELECT SUM(cr.amount) FROM credits cr WHERE cr.card_id=c.id AND cr.funding='principal'),0) AS available
    FROM cards c;
CREATE TABLE IF NOT EXISTS receipt_assignments (
    debit_id INTEGER PRIMARY KEY REFERENCES debits(id), cashier_id INTEGER NOT NULL REFERENCES staff(id),
    assigned_by INTEGER NOT NULL REFERENCES staff(id), assigned_at TEXT NOT NULL, reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS change_submissions (
    request_id INTEGER PRIMARY KEY REFERENCES requests(id), client_key TEXT UNIQUE,
    base_revision INTEGER, withdrawn_at TEXT
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, ref TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS debit_recovery_hold BEFORE INSERT ON debits
WHEN EXISTS(SELECT 1 FROM member_claims WHERE card_id=NEW.card_id AND basis='phone_issue' AND status='pending')
  OR EXISTS(SELECT 1 FROM credential_recoveries WHERE card_id=NEW.card_id AND completed_claim IS NULL)
BEGIN SELECT RAISE(ABORT,'card credential recovery in progress'); END;
DROP TRIGGER IF EXISTS debit_consistency;
CREATE TRIGGER debit_consistency BEFORE INSERT ON debits BEGIN
    SELECT CASE WHEN (SELECT value FROM settings WHERE name='mode')!='exclusive'
        OR EXISTS(SELECT 1 FROM gift_tenders t WHERE t.order_key=NEW.request_key AND
            (t.card_id!=NEW.card_id OR (SELECT available FROM principal_balances WHERE id=NEW.card_id)!=0))
        OR (NEW.root_id IS NOT NULL AND (
            (SELECT card_id FROM debits WHERE id=NEW.root_id)!=NEW.card_id OR
            EXISTS(SELECT 1 FROM gift_tenders t JOIN debits d ON d.request_key=t.order_key WHERE d.id=NEW.root_id)
            != EXISTS(SELECT 1 FROM gift_tenders WHERE order_key=NEW.request_key)))
        OR EXISTS(SELECT 1 FROM gift_tenders t WHERE t.order_key=NEW.request_key AND t.external_paid>0
                   AND (NEW.root_id IS NOT NULL OR NEW.after_amount!=0))
        OR NEW.before_amount != COALESCE((SELECT b.available FROM gift_balances b JOIN gift_tenders t
            ON t.card_id=b.card_id WHERE t.order_key=NEW.request_key),(SELECT available FROM principal_balances WHERE id=NEW.card_id))
        THEN RAISE(ABORT,'invalid debit state') END;
END;
CREATE TRIGGER IF NOT EXISTS debit_no_update BEFORE UPDATE ON debits BEGIN SELECT RAISE(ABORT,'immutable debit'); END;
CREATE TRIGGER IF NOT EXISTS debit_no_delete BEFORE DELETE ON debits BEGIN SELECT RAISE(ABORT,'immutable debit'); END;
CREATE TRIGGER IF NOT EXISTS card_no_update BEFORE UPDATE ON cards BEGIN SELECT RAISE(ABORT,'immutable opening'); END;
CREATE TRIGGER IF NOT EXISTS card_no_delete BEFORE DELETE ON cards BEGIN SELECT RAISE(ABORT,'immutable opening'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT,'immutable audit'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT,'immutable audit'); END;

-- Checkout metadata never changes the imported balance or the amount posted to a card.
CREATE TABLE IF NOT EXISTS sale_context (
    debit_id INTEGER PRIMARY KEY REFERENCES debits(id),
    store TEXT NOT NULL, business_day TEXT NOT NULL, bill TEXT NOT NULL,
    payment_store TEXT NOT NULL, ticket_total INTEGER NOT NULL CHECK(ticket_total>0),
    outside INTEGER NOT NULL CHECK(outside>=0)
);
CREATE INDEX IF NOT EXISTS ticket_lookup ON sale_context(store,business_day,bill);
CREATE TABLE IF NOT EXISTS receipt_checks (
    debit_id INTEGER PRIMARY KEY REFERENCES debits(id), signature TEXT NOT NULL,
    checked_by INTEGER NOT NULL REFERENCES staff(id), checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipt_owners (
    order_key TEXT PRIMARY KEY, staff_id INTEGER NOT NULL REFERENCES staff(id)
);
CREATE TABLE IF NOT EXISTS refund_balances (
    credit_id INTEGER PRIMARY KEY REFERENCES credits(id),
    available INTEGER NOT NULL CHECK(available>=0)
);
CREATE INDEX IF NOT EXISTS credit_order ON credits(debit_id);
CREATE INDEX IF NOT EXISTS supplement_order ON debits(root_id);
-- Attribute returns to the most recent supplement first. Each posting stays nonnegative.
CREATE VIEW IF NOT EXISTS posted_amounts AS
    SELECT d.id, min(d.amount,max(0,
      COALESCE((SELECT sum(c.amount) FROM credits c WHERE c.debit_id=coalesce(d.root_id,d.id)),0)
      -COALESCE((SELECT sum(x.amount) FROM debits x WHERE x.root_id=coalesce(d.root_id,d.id) AND x.id>d.id),0)
    )) AS returned
    FROM debits d;
COMMIT;
