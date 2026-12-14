"""Generate ~1,000 realistic Daily Brew orders and sample support tickets.

Preserves the exact sample rows from the assignment specification at the top of
orders.csv and tickets.csv, then adds deterministic synthetic data (seed=42).
"""

import csv
import os
import random
from datetime import datetime, timedelta

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

SAMPLE_ORDERS = [
    ["DB10231", "9876500011", "Asha R", "2026-11-20T10:12:00", "shipped", "Delhivery", "DL883201", "560034", "Cold Brew 6-pack x1", 540],
    ["DB10232", "9876500022", "Rohit K", "2026-11-21T14:40:00", "delivered", "BlueDart", "BD772110", "400050", "Beans 250g x2", 798],
    ["DB10233", "9876500011", "Asha R", "2026-11-25T09:05:00", "packed", "", "", "560034", "Instant Coffee x3", 747],
    ["DB10234", "9876500033", "Meera S", "2026-11-18T18:22:00", "returned", "Delhivery", "DL883355", "110017", "Cold Brew 6-pack x1", 540],
]

SAMPLE_TICKETS = [
    ["T501", "9876500011", "2026-11-26T11:00:00", "whatsapp", "where is my order??", "open"],
    ["T502", "9876500033", "2026-11-26T12:30:00", "email", "I never got my coffee, refund please", "open"],
]

FIRST_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ananya",
    "Diya", "Isha", "Kavya", "Meera", "Neha", "Priya", "Riya", "Sneha",
    "Karthik", "Nikhil", "Pranav", "Siddharth", "Tanvi", "Varun", "Pooja", "Vikram",
]
LAST_INITIALS = list("ABCDEFGHJKLMNPRSTV")

PINCODES = ["560034", "560001", "400050", "400001", "110017", "110001", "500081", "600001", "411001", "380015"]

PRODUCTS = [
    ("Cold Brew 6-pack", 540),
    ("Hazelnut Cold Brew 6-pack", 570),
    ("Beans 250g", 399),
    ("Instant Coffee 100g", 249),
]

COURIERS = [
    ("Delhivery", "DL"),
    ("BlueDart", "BD"),
    ("Xpressbees", "XB"),
    ("DTDC", "DT"),
]

TICKET_MESSAGES = {
    "packed": [
        "Order placed days ago, why is it still packed?",
        "Has my coffee shipped yet?",
        "Need urgent delivery update please",
    ],
    "shipped": [
        "where is my order?? tracking has not moved",
        "Courier hasn't delivered my cold brew yet",
        "It's been over a week since shipping, please check",
    ],
    "delivered": [
        "App says delivered but I didn't receive the parcel",
        "Received box with one leaked bottle, need help",
    ],
    "returned": [
        "Tracking says returned to origin, I want a refund",
        "Why was my order returned without calling me?",
    ],
}


def generate():
    rng = random.Random(42)
    os.makedirs(DATA_DIR, exist_ok=True)

    # Anchor to current local time so Today / Yesterday / Last 10 Days / Last Month
    # tabs always have realistic orders during live demos and reviews.
    anchor = datetime.now().replace(second=0, microsecond=0)
    today_start = anchor.replace(hour=0, minute=0, second=0, microsecond=0)

    # Create ~420 unique customers so customers realistically have multiple repeat orders.
    customers = []
    for idx in range(420):
        phone = f"98{76500100 + idx}"
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_INITIALS)}"
        pin = rng.choice(PINCODES)
        customers.append((phone, name, pin))

    orders = list(SAMPLE_ORDERS)
    used_awbs = {row[6] for row in SAMPLE_ORDERS if row[6]}

    # Grow to 1,000 total rows (996 generated + 4 sample rows).
    # Guarantee today (days_ago=0) and yesterday (days_ago=1) each have healthy volume.
    for i in range(996):
        order_id = f"DB{10235 + i}"
        phone, name, pin = rng.choice(customers)
        if i < 24:
            days_ago = 0
        elif i < 54:
            days_ago = 1
        else:
            days_ago = rng.randint(2, 29)

        if days_ago == 0:
            elapsed_mins = max(5, anchor.hour * 60 + anchor.minute)
            created_dt = today_start + timedelta(minutes=rng.randint(0, elapsed_mins))
        else:
            day_base = today_start - timedelta(days=days_ago)
            created_dt = day_base + timedelta(
                hours=rng.randint(0, 23),
                minutes=rng.randint(0, 59),
            )

        # Realistic status distribution based on order age.
        if days_ago <= 1:
            status = rng.choices(["packed", "shipped"], weights=[70, 30])[0]
        elif days_ago <= 6:
            status = rng.choices(["packed", "shipped", "delivered"], weights=[10, 60, 30])[0]
        else:
            # Keep ~12% stuck in 'shipped' >7 days ago to populate delayed-order flags.
            status = rng.choices(["delivered", "shipped", "returned"], weights=[78, 14, 8])[0]

        if status == "packed":
            courier, awb = "", ""
        else:
            courier, prefix = rng.choice(COURIERS)
            while True:
                candidate = f"{prefix}{rng.randint(100000, 999999)}"
                if candidate not in used_awbs:
                    used_awbs.add(candidate)
                    awb = candidate
                    break

        prod_name, unit_price = rng.choice(PRODUCTS)
        qty = rng.choices([1, 2, 3], weights=[65, 25, 10])[0]
        items = f"{prod_name} x{qty}"
        total = unit_price * qty

        orders.append([
            order_id,
            phone,
            name,
            created_dt.strftime("%Y-%m-%dT%H:%M:%S"),
            status,
            courier,
            awb,
            pin,
            items,
            total,
        ])

    orders_path = os.path.join(DATA_DIR, "orders.csv")
    with open(orders_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["order_id", "customer_phone", "customer_name", "created_at", "status", "courier", "awb", "pincode", "items", "total"])
        writer.writerows(orders)

    # Build tickets.csv starting with T501 and T502, plus realistic open/closed tickets.
    tickets = list(SAMPLE_TICKETS)
    # Give Asha R (9876500011) a second open ticket so >1 open ticket flag appears out-of-the-box.
    tickets.append(["T503", "9876500011", "2026-12-09T15:10:00", "email", "Following up again on DB10231, still not delivered!", "open"])

    # Pick distinct customers from delayed shipped and other orders so exactly 3 customers
    # (Asha R + 2 delayed customers) end up with 2 open tickets each.
    delayed_shipped = [
        o for o in orders[4:]
        if o[4] == "shipped" and (anchor - datetime.fromisoformat(o[3])).days > 7
    ]
    other_orders = [o for o in orders[4:] if o not in delayed_shipped]
    rng.shuffle(delayed_shipped)
    rng.shuffle(other_orders)

    seen_ticket_phones = {row[1] for row in SAMPLE_TICKETS}
    selected_delayed = []
    for o in delayed_shipped:
        if o[1] not in seen_ticket_phones:
            selected_delayed.append(o)
            seen_ticket_phones.add(o[1])
        if len(selected_delayed) == 12:
            break

    selected_other = []
    for o in other_orders:
        if o[1] not in seen_ticket_phones:
            selected_other.append(o)
            seen_ticket_phones.add(o[1])
        if len(selected_other) == 20:
            break

    ticket_seq = 504
    selected_for_tickets = selected_delayed + selected_other
    # Give 2 delayed customers a second open ticket (plus Asha R = 3 customers with 2 open tickets each).
    multi_ticket_phones = [o[1] for o in selected_delayed[:2]]

    for o in selected_for_tickets:
        phone = o[1]
        status = o[4]
        msg = rng.choice(TICKET_MESSAGES[status])
        t_dt = datetime.fromisoformat(o[3]) + timedelta(days=rng.randint(1, 3), hours=rng.randint(1, 8))
        if t_dt > anchor:
            t_dt = anchor - timedelta(hours=rng.randint(1, 6))
        t_status = "open" if ticket_seq <= 526 else "closed"
        channel = rng.choice(["whatsapp", "email", "instagram"])
        tickets.append([f"T{ticket_seq}", phone, t_dt.strftime("%Y-%m-%dT%H:%M:%S"), channel, msg, t_status])
        ticket_seq += 1

    for phone in multi_ticket_phones:
        t_dt = anchor - timedelta(hours=rng.randint(2, 18))
        tickets.append([
            f"T{ticket_seq}",
            phone,
            t_dt.strftime("%Y-%m-%dT%H:%M:%S"),
            "whatsapp",
            "Still waiting for an update from yesterday!",
            "open",
        ])
        ticket_seq += 1

    tickets_path = os.path.join(DATA_DIR, "tickets.csv")
    with open(tickets_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["ticket_id", "customer_phone", "created_at", "channel", "message", "status"])
        writer.writerows(tickets)

    print(f"Generated {len(orders)} orders -> {orders_path}")
    print(f"Generated {len(tickets)} tickets -> {tickets_path}")


if __name__ == "__main__":
    generate()
