import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path("data/postcards.db")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = _connect()

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS approved_postcards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_message TEXT NOT NULL,
            final_message TEXT NOT NULL,
            moderation_json TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_code TEXT NOT NULL UNIQUE,
            customer_name TEXT NOT NULL,
            original_prompt TEXT NOT NULL,
            selected_postcard TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'placed',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS support_tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_code TEXT NOT NULL UNIQUE,
            customer_name TEXT NOT NULL,
            order_code TEXT NOT NULL,
            message TEXT NOT NULL,
            receipt_path TEXT,
            category TEXT NOT NULL,
            urgency TEXT NOT NULL,
            sentiment TEXT NOT NULL,
            route_queue TEXT NOT NULL,
            next_action TEXT NOT NULL,
            triage_confidence REAL NOT NULL,
            status TEXT NOT NULL,
            ack_sent INTEGER NOT NULL DEFAULT 0,
            refund_triggered INTEGER NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ticket_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_code TEXT NOT NULL,
            step_name TEXT NOT NULL,
            detail_json TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS generation_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_code TEXT NOT NULL UNIQUE,
            customer_name TEXT NOT NULL,
            prompt TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS generation_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_code TEXT NOT NULL,
            order_code TEXT,
            step_name TEXT NOT NULL,
            detail_json TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    conn.commit()
    conn.close()


def save_approved(original_message: str, final_message: str, moderation_json: str) -> int:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO approved_postcards (original_message, final_message, moderation_json)
        VALUES (?, ?, ?)
        """,
        (original_message, final_message, moderation_json),
    )
    conn.commit()
    row_id = cur.lastrowid
    conn.close()
    return int(row_id)


def create_order(customer_name: str, original_prompt: str, selected_postcard: str) -> dict[str, Any]:
    conn = _connect()
    cur = conn.cursor()

    cur.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM orders")
    next_id = int(cur.fetchone()["next_id"])
    order_code = f"ORD-{next_id:05d}"

    cur.execute(
        """
        INSERT INTO orders (order_code, customer_name, original_prompt, selected_postcard)
        VALUES (?, ?, ?, ?)
        """,
        (order_code, customer_name, original_prompt, selected_postcard),
    )
    conn.commit()

    cur.execute("SELECT * FROM orders WHERE order_code = ?", (order_code,))
    row = dict(cur.fetchone())
    conn.close()
    return row


def list_orders() -> list[dict[str, Any]]:
    conn = _connect()
    cur = conn.cursor()
    cur.execute("SELECT * FROM orders ORDER BY id DESC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def order_exists(order_code: str) -> bool:
    conn = _connect()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM orders WHERE order_code = ?", (order_code,))
    exists = cur.fetchone() is not None
    conn.close()
    return exists


def create_support_ticket(ticket: dict[str, Any]) -> dict[str, Any]:
    conn = _connect()
    cur = conn.cursor()

    cur.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM support_tickets")
    next_id = int(cur.fetchone()["next_id"])
    ticket_code = f"TKT-{next_id:05d}"

    cur.execute(
        """
        INSERT INTO support_tickets (
            ticket_code, customer_name, order_code, message, receipt_path,
            category, urgency, sentiment, route_queue, next_action,
            triage_confidence, status, ack_sent, refund_triggered
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ticket_code,
            ticket["customer_name"],
            ticket["order_code"],
            ticket["message"],
            ticket.get("receipt_path"),
            ticket["category"],
            ticket["urgency"],
            ticket["sentiment"],
            ticket["route_queue"],
            ticket["next_action"],
            float(ticket["triage_confidence"]),
            ticket["status"],
            1 if ticket.get("ack_sent", False) else 0,
            1 if ticket.get("refund_triggered", False) else 0,
        ),
    )

    conn.commit()
    cur.execute("SELECT * FROM support_tickets WHERE ticket_code = ?", (ticket_code,))
    row = dict(cur.fetchone())
    conn.close()
    return row


def list_tickets() -> list[dict[str, Any]]:
    conn = _connect()
    cur = conn.cursor()
    cur.execute("SELECT * FROM support_tickets ORDER BY id DESC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def add_ticket_logs(ticket_code: str, logs: list[dict[str, Any]]) -> None:
    if not logs:
        return

    conn = _connect()
    cur = conn.cursor()
    for log in logs:
        cur.execute(
            """
            INSERT INTO ticket_logs (ticket_code, step_name, detail_json)
            VALUES (?, ?, ?)
            """,
            (ticket_code, log["step"], log["detail_json"]),
        )
    conn.commit()
    conn.close()


def get_ticket_logs(ticket_code: str) -> list[dict[str, Any]]:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT ticket_code, step_name, detail_json, created_at FROM ticket_logs WHERE ticket_code = ? ORDER BY id ASC",
        (ticket_code,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def create_generation_session(customer_name: str, prompt: str) -> str:
    conn = _connect()
    cur = conn.cursor()
    cur.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM generation_sessions")
    next_id = int(cur.fetchone()["next_id"])
    session_code = f"GEN-{next_id:05d}"
    cur.execute(
        """
        INSERT INTO generation_sessions (session_code, customer_name, prompt)
        VALUES (?, ?, ?)
        """,
        (session_code, customer_name, prompt),
    )
    conn.commit()
    conn.close()
    return session_code


def add_generation_log(session_code: str, step_name: str, detail_json: str, order_code: str | None = None) -> None:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO generation_logs (session_code, order_code, step_name, detail_json)
        VALUES (?, ?, ?, ?)
        """,
        (session_code, order_code, step_name, detail_json),
    )
    conn.commit()
    conn.close()


def attach_generation_logs_to_order(session_code: str, order_code: str) -> None:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        """
        UPDATE generation_logs
        SET order_code = ?
        WHERE session_code = ? AND (order_code IS NULL OR order_code = '')
        """,
        (order_code, session_code),
    )
    conn.commit()
    conn.close()


def get_generation_logs_for_order(order_code: str) -> list[dict[str, Any]]:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT order_code, session_code, step_name, detail_json, created_at
        FROM generation_logs
        WHERE order_code = ?
        ORDER BY id ASC
        """,
        (order_code,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows
