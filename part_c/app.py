"""Flask web app for Part C: Daily Brew 'Where is my order?' support tool."""

import os
from flask import Flask, jsonify, render_template, request

from llm_client import call_provider
from part_c.db import (
    DEFAULT_DB_PATH,
    get_flagged_summary,
    get_open_tickets_enriched,
    get_orders_by_timeframe,
    get_ticket_context,
    init_db,
    search_customer_orders,
    send_ticket_reply,
)

app = Flask(__name__, template_folder="templates")


def ensure_db():
    init_db(DEFAULT_DB_PATH, force_reload=False)


@app.route("/")
def index():
    ensure_db()
    q = request.args.get("q", "").strip()
    tab = request.args.get("tab", "latest").strip().lower()
    search_result = search_customer_orders(q, db_path=DEFAULT_DB_PATH) if q else None
    recent_orders = get_orders_by_timeframe(tab, limit=50, db_path=DEFAULT_DB_PATH)
    tickets = get_open_tickets_enriched(db_path=DEFAULT_DB_PATH)
    summary = get_flagged_summary(db_path=DEFAULT_DB_PATH)
    return render_template(
        "index.html",
        query=q,
        active_tab=recent_orders["active_tab"],
        recent_orders=recent_orders,
        search_result=search_result,
        tickets=tickets,
        summary=summary,
    )


@app.route("/api/orders")
def api_orders():
    ensure_db()
    tab = request.args.get("tab", "latest").strip().lower()
    try:
        limit = int(request.args.get("limit", "50"))
    except ValueError:
        limit = 50
    return jsonify(get_orders_by_timeframe(tab, limit=limit, db_path=DEFAULT_DB_PATH))


@app.route("/api/search")
def api_search():
    ensure_db()
    q = request.args.get("q", "").strip()
    return jsonify(search_customer_orders(q, db_path=DEFAULT_DB_PATH))


TONE_INSTRUCTIONS = {
    "natural": "Rewrite to sound natural, warm, empathetic, and crystal clear.",
    "polite": "Rewrite in a more polite, courteous, and reassuring tone.",
    "shorter": "Rewrite to be concise and crisp (2-3 short sentences max) without losing key facts.",
    "empathetic": "Rewrite to sound extra empathetic and sincerely apologetic while staying helpful.",
    "hinglish": "Rewrite in friendly, natural Hinglish (Romanized Hindi + English, e.g., 'Hi Asha, aapka order...'), keeping English order IDs/AWBs intact.",
}


@app.route("/api/tickets/<ticket_id>/rewrite", methods=["POST"])
def api_rewrite(ticket_id):
    ensure_db()
    payload = request.get_json(silent=True) or {}
    draft = (payload.get("draft") or "").strip()
    tone = (payload.get("tone") or "natural").strip().lower()
    if not draft:
        return jsonify({"ok": False, "error": "Draft text cannot be empty."}), 400

    ctx = get_ticket_context(ticket_id, db_path=DEFAULT_DB_PATH)
    if not ctx:
        return jsonify({"ok": False, "error": f"Ticket {ticket_id} not found."}), 404

    tone_guide = TONE_INSTRUCTIONS.get(tone, TONE_INSTRUCTIONS["natural"])
    order = ctx["latest_order"]
    order_info = (
        f"Order ID: {order['order_id']}, Status: {order['status']}, Items: {order['items']}, "
        f"Courier: {order['courier'] or 'N/A'}, AWB: {order['awb'] or 'N/A'}"
        if order
        else "No order matched yet."
    )

    system_prompt = (
        "You are a senior customer support specialist at Daily Brew (a D2C coffee brand). "
        f"{tone_guide} "
        "Preserve all exact facts (Order ID, AWB, courier, items, timelines) from the draft/context without inventing new tracking info or promises. "
        "Return ONLY the final customer reply text—no quotes, no preamble, no markdown bullets unless already needed."
    )
    user_prompt = (
        f"Customer message: {ctx['ticket']['message']}\n"
        f"Order context: {order_info}\n\n"
        f"Current draft to rewrite:\n{draft}"
    )

    try:
        rewritten, _, _, model_used = call_provider(system_prompt, user_prompt, tier="fast")
    except Exception as exc:
        return jsonify({
            "ok": False,
            "error": f"AI rewrite unavailable ({exc}). Your current draft was kept unchanged.",
        }), 503

    if not rewritten:
        return jsonify({
            "ok": False,
            "error": "AI returned an empty rewrite. Your current draft was kept unchanged.",
        }), 502

    return jsonify({"ok": True, "ticket_id": ticket_id, "rewritten": rewritten, "model": model_used})


@app.route("/api/tickets/<ticket_id>/reply", methods=["POST"])
def api_reply(ticket_id):
    ensure_db()
    payload = request.get_json(silent=True) or {}
    reply_text = (payload.get("reply") or request.form.get("reply") or "").strip()
    if not reply_text:
        return jsonify({"ok": False, "error": "Reply text cannot be empty."}), 400
    updated = send_ticket_reply(ticket_id, reply_text, db_path=DEFAULT_DB_PATH)
    if not updated:
        return jsonify({"ok": False, "error": f"Ticket {ticket_id} not found."}), 404
    return jsonify({"ok": True, "ticket_id": ticket_id})


@app.route("/api/reset", methods=["POST"])
def api_reset():
    init_db(DEFAULT_DB_PATH, force_reload=True)
    return jsonify({"ok": True})


if __name__ == "__main__":
    ensure_db()
    port = int(os.getenv("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=True)
