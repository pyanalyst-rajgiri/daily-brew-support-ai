"""Unit and integration tests for Part C ('Where is my order?' support tool)."""

import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from part_c.app import app
from part_c.db import (
    build_suggested_reply,
    get_flagged_summary,
    get_open_tickets_enriched,
    init_db,
    search_customer_orders,
    send_ticket_reply,
)


class PartCSupportToolTests(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        init_db(self.db_path, force_reload=True)
        self.now = datetime(2026, 12, 11, 18, 0, 0)

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_search_by_phone_order_id_and_awb_returns_all_customer_orders_newest_first(self):
        for query in ["9876500011", "DB10231", "DL883201"]:
            res = search_customer_orders(query, db_path=self.db_path, now=self.now)
            self.assertEqual(res["matched_phone"], "9876500011")
            order_ids = [o["order_id"] for o in res["orders"]]
            self.assertEqual(order_ids, ["DB10233", "DB10231"])

    def test_flags_delayed_shipped_and_multi_open_tickets(self):
        summary = get_flagged_summary(db_path=self.db_path, now=self.now)
        self.assertEqual(summary["total_orders"], 1000)
        delayed_ids = {o["order_id"] for o in summary["delayed_orders"]}
        self.assertIn("DB10231", delayed_ids)
        self.assertNotIn("DB10233", delayed_ids)  # packed, not shipped
        self.assertNotIn("DB10232", delayed_ids)  # delivered
        multi_phones = {c["customer_phone"] for c in summary["multi_ticket_customers"]}
        self.assertIn("9876500011", multi_phones)

    def test_suggested_replies_cover_all_statuses(self):
        for status, keyword in [
            ("packed", "packed"),
            ("shipped", "on the way"),
            ("delivered", "delivered"),
            ("returned", "returned to origin"),
        ]:
            order = {
                "order_id": "DB99999",
                "items": "Cold Brew 6-pack x1",
                "status": status,
                "courier": "Delhivery",
                "awb": "DL123456",
            }
            reply = build_suggested_reply("Asha", order, delayed=False)
            self.assertIn(keyword, reply.lower())

        delayed_reply = build_suggested_reply(
            "Asha",
            {"order_id": "DB10231", "items": "Cold Brew 6-pack x1", "status": "shipped", "courier": "Delhivery", "awb": "DL883201"},
            delayed=True,
        )
        self.assertIn("over 7 days ago", delayed_reply.lower())

    def test_edit_and_send_reply_closes_ticket(self):
        before = [t["ticket_id"] for t in get_open_tickets_enriched(db_path=self.db_path, now=self.now)]
        self.assertIn("T501", before)
        ok = send_ticket_reply("T501", "Edited custom reply sent to Asha.", db_path=self.db_path)
        self.assertTrue(ok)
        after = [t["ticket_id"] for t in get_open_tickets_enriched(db_path=self.db_path, now=self.now)]
        self.assertNotIn("T501", after)

    def test_flask_routes_work(self):
        client = app.test_client()
        resp = client.get("/?q=DB10231")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"DB10233", resp.data)
        self.assertIn(b"DB10231", resp.data)

        api_resp = client.get("/api/search?q=DL883201")
        self.assertEqual(api_resp.status_code, 200)
        self.assertEqual(api_resp.get_json()["matched_phone"], "9876500011")

    def test_leaked_bottle_ticket_generates_damage_replacement_reply(self):
        order = {
            "order_id": "DB88888",
            "items": "Cold Brew 6-pack x1",
            "status": "delivered",
            "courier": "BlueDart",
            "awb": "BD999000",
        }
        reply = build_suggested_reply(
            "Priya N",
            order,
            delayed=False,
            ticket_message="Received box with one leaked bottle, need help",
        )
        lower = reply.lower()
        self.assertIn("sorry", lower)
        self.assertIn("photo", lower)
        self.assertIn("replacement", lower)
        self.assertIn("refund", lower)
        self.assertIn("DB88888", reply)

    def test_rewrite_endpoint_success_and_graceful_fallback(self):
        client = app.test_client()
        with patch("part_c.app.call_provider", return_value=("Hi Asha, rewritten politely.", 40, 12, "mock-fast")):
            ok_resp = client.post(
                "/api/tickets/T501/rewrite",
                json={"draft": "Hi Asha, checking your order.", "tone": "polite"},
            )
            self.assertEqual(ok_resp.status_code, 200)
            payload = ok_resp.get_json()
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["rewritten"], "Hi Asha, rewritten politely.")

        with patch("part_c.app.call_provider", side_effect=RuntimeError("Missing GROQ_API_KEY in .env")):
            err_resp = client.post(
                "/api/tickets/T501/rewrite",
                json={"draft": "Hi Asha, checking your order.", "tone": "shorter"},
            )
            self.assertEqual(err_resp.status_code, 503)
            err_payload = err_resp.get_json()
            self.assertFalse(err_payload["ok"])
            self.assertIn("unavailable", err_payload["error"].lower())


if __name__ == "__main__":
    unittest.main()
