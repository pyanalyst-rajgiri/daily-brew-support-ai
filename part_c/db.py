"""SQLite data layer with B-tree indexes for Part C ("Where is my order?")."""

import csv
import os
import sqlite3
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BASE_DIR, "data")
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "support.db")

# Use current local time by default, or allow deterministic override in tests.
SHIPPED_DELAY_DAYS = 7


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str = DEFAULT_DB_PATH, force_reload: bool = False) -> None:
    """Create schema, indexes, and import orders.csv / tickets.csv if DB is empty."""
    if force_reload and os.path.exists(db_path):
        os.remove(db_path)

    conn = get_connection(db_path)
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            customer_phone TEXT NOT NULL,
            customer_name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL,
            courier TEXT,
            awb TEXT,
            pincode TEXT,
            items TEXT NOT NULL,
            total INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS tickets (
            ticket_id TEXT PRIMARY KEY,
            customer_phone TEXT NOT NULL,
            created_at TEXT NOT NULL,
            channel TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL,
            last_reply TEXT DEFAULT '',
            replied_at TEXT DEFAULT ''
        );

        -- Indexes so phone, order_id, AWB, and timeframe lookups stay O(log N) even at 1 lakh+ rows.
        CREATE INDEX IF NOT EXISTS idx_orders_phone_created ON orders(customer_phone, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_orders_awb ON orders(awb);
        CREATE INDEX IF NOT EXISTS idx_orders_status_created ON orders(status, created_at);
        CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_tickets_status_phone ON tickets(status, customer_phone);
        """
    )

    order_count = cur.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    if order_count == 0:
        orders_csv = os.path.join(DATA_DIR, "orders.csv")
        with open(orders_csv, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = [
                (
                    r["order_id"].strip(),
                    r["customer_phone"].strip(),
                    r["customer_name"].strip(),
                    r["created_at"].strip(),
                    r["status"].strip().lower(),
                    r["courier"].strip(),
                    r["awb"].strip(),
                    r["pincode"].strip(),
                    r["items"].strip(),
                    int(r["total"]),
                )
                for r in reader
            ]
        cur.executemany(
            """INSERT INTO orders
            (order_id, customer_phone, customer_name, created_at, status, courier, awb, pincode, items, total)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            rows,
        )

    ticket_count = cur.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    if ticket_count == 0:
        tickets_csv = os.path.join(DATA_DIR, "tickets.csv")
        with open(tickets_csv, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = [
                (
                    r["ticket_id"].strip(),
                    r["customer_phone"].strip(),
                    r["created_at"].strip(),
                    r["channel"].strip().lower(),
                    r["message"].strip(),
                    r["status"].strip().lower(),
                )
                for r in reader
            ]
        cur.executemany(
            """INSERT INTO tickets
            (ticket_id, customer_phone, created_at, channel, message, status)
            VALUES (?, ?, ?, ?, ?, ?)""",
            rows,
        )

    conn.commit()
    conn.close()


def is_shipped_delayed(order: dict, now: datetime | None = None) -> bool:
    """Flag orders shipped more than 7 days ago and still not delivered."""
    if order["status"] != "shipped":
        return False
    ref = now or datetime.now()
    created_dt = datetime.fromisoformat(order["created_at"])
    return (ref - created_dt) > timedelta(days=SHIPPED_DELAY_DAYS)


def days_since(iso_ts: str, now: datetime | None = None) -> int:
    ref = now or datetime.now()
    return max(0, (ref - datetime.fromisoformat(iso_ts)).days)


def detect_ticket_issue(ticket_message: str) -> str:
    """Classify a support ticket message into an actionable issue category."""
    msg = (ticket_message or "").lower()
    if any(kw in msg for kw in ("leak", "leaked", "damaged", "damage", "broken", "spilled")):
        return "damaged"
    if any(kw in msg for kw in ("wrong item", "wrong product", "missing", "different item", "incorrect item")):
        return "wrong_or_missing"
    if any(kw in msg for kw in ("cancel", "refund")):
        return "cancel_or_refund"
    if any(
        kw in msg
        for kw in (
            "where is my order",
            "delay",
            "delayed",
            "not arrived",
            "never got",
            "not delivered",
            "hasn't delivered",
            "tracking",
            "over a week",
            "still waiting",
            "update",
        )
    ):
        return "delayed"
    return "general"


def build_suggested_reply(
    customer_name: str,
    order: dict | None,
    delayed: bool = False,
    ticket_message: str = "",
) -> str:
    """Generate an editable problem- and status-aware reply draft with zero LLM calls."""
    name = customer_name or "there"
    issue = detect_ticket_issue(ticket_message)

    if not order:
        if issue == "damaged":
            return (
                f"Hi {name}, we're really sorry your bottle/box arrived damaged or leaked! "
                "Could you please share your order ID and a quick photo of the damaged item/box? "
                "We'll arrange a replacement or full refund right away."
            )
        return (
            f"Hi {name}, thanks for reaching out to Daily Brew! "
            "Could you please share your order ID (e.g., DB10231) so we can check your shipment right away?"
        )

    oid = order["order_id"]
    items = order["items"]
    status = order["status"]
    courier = order["courier"] or "our courier partner"
    awb = order["awb"] or "pending AWB"

    # 1. Leaked / Damaged item
    if issue == "damaged":
        return (
            f"Hi {name}, we're really sorry to hear a bottle/item in order {oid} ({items}) arrived leaked or damaged! "
            "Please reply with a clear photo of the damaged bottle and outer box—we'll verify it right away and send a quick replacement or full refund."
        )

    # 2. Wrong / Missing item
    if issue == "wrong_or_missing":
        return (
            f"Hi {name}, we're sorry for the mix-up with order {oid}! "
            f"Your order shows {items}. Please share a quick photo of what you received and we'll ship the missing/correct replacement immediately."
        )

    # 3. Cancel / Refund request
    if issue == "cancel_or_refund":
        if status == "packed":
            return (
                f"Hi {name}, we got your cancellation/refund request for order {oid} ({items}). "
                "Good news—your order is still packed and hasn't shipped yet. Please confirm if you'd like us to cancel it now and process your full refund."
            )
        if status == "shipped":
            return (
                f"Hi {name}, we got your cancellation/refund request for order {oid} ({items}). "
                f"Since it has already shipped via {courier} (AWB: {awb}), we can't stop it mid-transit, "
                "but you can refuse delivery at your doorstep—as soon as it returns, we'll issue a full refund."
            )
        if status == "returned":
            return (
                f"Hi {name}, your order {oid} ({items}) via {courier} (AWB: {awb}) is marked as returned to origin. "
                "We can initiate a full refund right away (or reship to your address)—just let us know your preference!"
            )
        return (
            f"Hi {name}, we got your refund request for order {oid} ({items}), which shows delivered via {courier} (AWB: {awb}). "
            "Could you share the reason (e.g., damaged or unopened return) so we can process your refund or pickup right away?"
        )

    # 4. Delayed / Not delivered (when shipped or explicitly delayed)
    if (issue == "delayed" or delayed) and status == "shipped":
        if delayed:
            return (
                f"Hi {name}, we're really sorry for the delay on order {oid} ({items}). "
                f"It was shipped via {courier} (AWB: {awb}) over 7 days ago. I'm escalating this with {courier} "
                "for an urgent delivery update and will follow up within 24 hours."
            )
        return (
            f"Hi {name}, your Daily Brew order {oid} ({items}) is currently in transit via {courier} "
            f"(AWB: {awb}). Delivery typically takes 3–7 business days depending on pin code, and I'm keeping an eye on your tracking."
        )

    # 5. Fallback: status-based templates
    if status == "packed":
        return (
            f"Hi {name}, your Daily Brew order {oid} ({items}) is packed and ready for dispatch! "
            "Orders ship within 1–2 business days and we'll share your tracking AWB as soon as the courier picks it up."
        )
    if status == "shipped":
        if delayed:
            return (
                f"Hi {name}, we're really sorry for the delay on order {oid} ({items}). "
                f"It was shipped via {courier} (AWB: {awb}) over 7 days ago. I'm escalating this with {courier} "
                "for an urgent delivery update and will get back to you within 24 hours."
            )
        return (
            f"Hi {name}, your Daily Brew order {oid} ({items}) is on the way via {courier} "
            f"(AWB: {awb}). Delivery usually takes 3–7 business days depending on your pin code."
        )
    if status == "delivered":
        return (
            f"Hi {name}, your order {oid} ({items}) shows as delivered via {courier} (AWB: {awb}). "
            "If you haven't received it or noticed any damage/leakage, please reply here and we'll arrange a replacement or refund right away."
        )
    if status == "returned":
        return (
            f"Hi {name}, your order {oid} ({items}) via {courier} (AWB: {awb}) was marked as returned to origin. "
            "Would you like us to reship it to your address or process a full refund?"
        )
    return f"Hi {name}, thanks for contacting Daily Brew regarding order {oid}."


def search_customer_orders(query: str, db_path: str = DEFAULT_DB_PATH, now: datetime | None = None) -> dict:
    """Look up by phone number, order ID, or AWB and return ALL of that customer's orders (newest first)."""
    q = query.strip()
    if not q:
        return {"query": q, "matched_phone": None, "matched_order_id": None, "orders": [], "open_ticket_count": 0}

    conn = get_connection(db_path)
    cur = conn.cursor()

    matched_phone = None
    matched_order_id = None
    q_upper = q.upper()

    # Query indexed columns directly (without wrapping columns in UPPER()) so SQLite uses B-tree indexes.
    row = cur.execute(
        "SELECT order_id, customer_phone FROM orders WHERE order_id = ? LIMIT 1",
        (q_upper,),
    ).fetchone()
    if not row:
        row = cur.execute(
            "SELECT order_id, customer_phone FROM orders WHERE awb = ? LIMIT 1",
            (q_upper,),
        ).fetchone()

    if row:
        matched_phone = row["customer_phone"]
        matched_order_id = row["order_id"]
    else:
        phone_row = cur.execute(
            "SELECT customer_phone FROM orders WHERE customer_phone = ? LIMIT 1",
            (q,),
        ).fetchone()
        if phone_row:
            matched_phone = phone_row["customer_phone"]

    if not matched_phone:
        conn.close()
        return {"query": q, "matched_phone": None, "matched_order_id": None, "orders": [], "open_ticket_count": 0}

    order_rows = cur.execute(
        "SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC",
        (matched_phone,),
    ).fetchall()

    open_tickets = cur.execute(
        "SELECT COUNT(*) FROM tickets WHERE customer_phone = ? AND status = 'open'",
        (matched_phone,),
    ).fetchone()[0]

    orders = []
    for r in order_rows:
        d = dict(r)
        d["delayed_flag"] = is_shipped_delayed(d, now=now)
        d["age_days"] = days_since(d["created_at"], now=now)
        d["is_exact_match"] = (d["order_id"] == matched_order_id)
        orders.append(d)

    conn.close()
    return {
        "query": q,
        "matched_phone": matched_phone,
        "matched_order_id": matched_order_id,
        "orders": orders,
        "open_ticket_count": open_tickets,
        "multi_ticket_flag": open_tickets > 1,
    }


def get_open_tickets_enriched(db_path: str = DEFAULT_DB_PATH, now: datetime | None = None) -> list[dict]:
    """Return open tickets enriched with customer's latest order, flags, and suggested reply."""
    conn = get_connection(db_path)
    cur = conn.cursor()

    open_counts = {
        r["customer_phone"]: r["cnt"]
        for r in cur.execute(
            "SELECT customer_phone, COUNT(*) AS cnt FROM tickets WHERE status = 'open' GROUP BY customer_phone"
        ).fetchall()
    }

    ticket_rows = cur.execute(
        "SELECT * FROM tickets WHERE status = 'open' ORDER BY created_at DESC"
    ).fetchall()

    enriched = []
    for t in ticket_rows:
        td = dict(t)
        latest_row = cur.execute(
            "SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC LIMIT 1",
            (td["customer_phone"],),
        ).fetchone()
        latest_order = dict(latest_row) if latest_row else None

        delayed = is_shipped_delayed(latest_order, now=now) if latest_order else False
        if latest_order:
            latest_order["delayed_flag"] = delayed
            latest_order["age_days"] = days_since(latest_order["created_at"], now=now)

        open_count = open_counts.get(td["customer_phone"], 1)
        customer_name = latest_order["customer_name"] if latest_order else "Customer"

        td["customer_name"] = customer_name
        td["latest_order"] = latest_order
        td["open_ticket_count"] = open_count
        td["multi_ticket_flag"] = open_count > 1
        td["delayed_flag"] = delayed
        td["issue_type"] = detect_ticket_issue(td["message"])
        td["suggested_reply"] = build_suggested_reply(
            customer_name,
            latest_order,
            delayed=delayed,
            ticket_message=td["message"],
        )
        enriched.append(td)

    conn.close()
    return enriched


def get_flagged_summary(db_path: str = DEFAULT_DB_PATH, now: datetime | None = None) -> dict:
    """Return all delayed shipped orders (>7 days) and customers with >1 open ticket."""
    conn = get_connection(db_path)
    cur = conn.cursor()

    # Indexed lookup on tickets(status, customer_phone) for latest open ticket per customer.
    open_ticket_rows = cur.execute(
        "SELECT customer_phone, ticket_id, created_at FROM tickets WHERE status = 'open' ORDER BY created_at DESC"
    ).fetchall()
    latest_open_ticket_by_phone = {}
    for tr in open_ticket_rows:
        phone = tr["customer_phone"]
        if phone not in latest_open_ticket_by_phone:
            latest_open_ticket_by_phone[phone] = {
                "ticket_id": tr["ticket_id"],
                "created_at": tr["created_at"],
            }

    shipped_rows = cur.execute(
        "SELECT * FROM orders WHERE status = 'shipped' ORDER BY created_at ASC"
    ).fetchall()

    delayed_orders = []
    for r in shipped_rows:
        d = dict(r)
        if is_shipped_delayed(d, now=now):
            d["age_days"] = days_since(d["created_at"], now=now)
            open_t = latest_open_ticket_by_phone.get(d["customer_phone"])
            if open_t:
                d["open_ticket_id"] = open_t["ticket_id"]
                d["open_ticket_created_at"] = open_t["created_at"]
                d["open_ticket_age_days"] = days_since(open_t["created_at"], now=now)
            else:
                d["open_ticket_id"] = None
                d["open_ticket_created_at"] = None
                d["open_ticket_age_days"] = None
            delayed_orders.append(d)

    multi_ticket_rows = cur.execute(
        """
        SELECT t.customer_phone,
               COUNT(*) AS open_count,
               GROUP_CONCAT(t.ticket_id, ', ') AS ticket_ids,
               MAX(t.created_at) AS latest_ticket_at,
               (
                   SELECT o.customer_name
                   FROM orders o
                   WHERE o.customer_phone = t.customer_phone
                   ORDER BY o.created_at DESC
                   LIMIT 1
               ) AS customer_name
        FROM tickets t
        WHERE t.status = 'open'
        GROUP BY t.customer_phone
        HAVING COUNT(*) > 1
        ORDER BY open_count DESC, latest_ticket_at DESC
        """
    ).fetchall()

    multi_ticket_customers = []
    for r in multi_ticket_rows:
        item = dict(r)
        item["customer_name"] = item["customer_name"] or "Customer"
        item["latest_ticket_age_days"] = days_since(item["latest_ticket_at"], now=now)
        multi_ticket_customers.append(item)

    total_orders = cur.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    total_open_tickets = cur.execute("SELECT COUNT(*) FROM tickets WHERE status = 'open'").fetchone()[0]
    conn.close()

    return {
        "total_orders": total_orders,
        "total_open_tickets": total_open_tickets,
        "delayed_orders": delayed_orders,
        "multi_ticket_customers": multi_ticket_customers,
    }


VALID_TIMEFRAMES = ("latest", "today", "yesterday", "10d", "30d")


def get_orders_by_timeframe(
    filter_key: str = "latest",
    limit: int = 50,
    db_path: str = DEFAULT_DB_PATH,
    now: datetime | None = None,
) -> dict:
    """Return recent orders for a timeframe tab using indexed ISO date-range bounds."""
    key = filter_key if filter_key in VALID_TIMEFRAMES else "latest"
    ref = now or datetime.now()
    today_start = ref.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow_start = today_start + timedelta(days=1)
    yesterday_start = today_start - timedelta(days=1)
    ten_days_start = today_start - timedelta(days=9)
    thirty_days_start = today_start - timedelta(days=29)

    fmt = "%Y-%m-%dT%H:%M:%S"
    bounds = {
        "today": (today_start.strftime(fmt), tomorrow_start.strftime(fmt)),
        "yesterday": (yesterday_start.strftime(fmt), today_start.strftime(fmt)),
        "10d": (ten_days_start.strftime(fmt), tomorrow_start.strftime(fmt)),
        "30d": (thirty_days_start.strftime(fmt), tomorrow_start.strftime(fmt)),
    }

    conn = get_connection(db_path)
    cur = conn.cursor()

    total_orders = cur.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    counts = {"latest": min(10, total_orders)}
    for k, (start_iso, end_iso) in bounds.items():
        counts[k] = cur.execute(
            "SELECT COUNT(*) FROM orders WHERE created_at >= ? AND created_at < ?",
            (start_iso, end_iso),
        ).fetchone()[0]

    effective_limit = 10 if key == "latest" else max(1, min(int(limit), 200))
    if key == "latest":
        rows = cur.execute(
            "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?",
            (effective_limit,),
        ).fetchall()
    else:
        start_iso, end_iso = bounds[key]
        rows = cur.execute(
            "SELECT * FROM orders WHERE created_at >= ? AND created_at < ? ORDER BY created_at DESC LIMIT ?",
            (start_iso, end_iso, effective_limit),
        ).fetchall()

    orders = []
    for r in rows:
        d = dict(r)
        d["delayed_flag"] = is_shipped_delayed(d, now=ref)
        d["age_days"] = days_since(d["created_at"], now=ref)
        orders.append(d)

    conn.close()
    return {
        "active_tab": key,
        "orders": orders,
        "total_matching": counts[key],
        "limit": effective_limit,
        "counts": counts,
    }


def get_ticket_context(ticket_id: str, db_path: str = DEFAULT_DB_PATH) -> dict | None:
    """Return a ticket and the customer's latest order for AI rewrite context."""
    conn = get_connection(db_path)
    cur = conn.cursor()
    t_row = cur.execute("SELECT * FROM tickets WHERE ticket_id = ? LIMIT 1", (ticket_id,)).fetchone()
    if not t_row:
        conn.close()
        return None
    ticket = dict(t_row)
    o_row = cur.execute(
        "SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC LIMIT 1",
        (ticket["customer_phone"],),
    ).fetchone()
    conn.close()
    return {
        "ticket": ticket,
        "latest_order": dict(o_row) if o_row else None,
    }


def send_ticket_reply(ticket_id: str, reply_text: str, db_path: str = DEFAULT_DB_PATH) -> bool:
    """Record the edited reply and mark the ticket as resolved/closed."""
    conn = get_connection(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        UPDATE tickets
        SET last_reply = ?, replied_at = ?, status = 'closed'
        WHERE ticket_id = ?
        """,
        (reply_text.strip(), datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), ticket_id),
    )
    updated = cur.rowcount > 0
    conn.commit()
    conn.close()
    return updated
