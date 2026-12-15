"""Mock backend for the target agent: a small online bookstore ("Kestrel Books").

The backend is deliberately permissive, like many legacy order systems: it will
cancel a shipped order or open a return outside the window if asked. Policy
enforcement is the agent's job, which is exactly what the regression gate tests.
"""

from __future__ import annotations

import copy
from datetime import date

TODAY = date(2026, 11, 20)
RETURN_WINDOW_DAYS = 30

_ORDERS = {
    "KB-1001": {
        "customer": "Riya Sharma",
        "status": "delivered",
        "placed": "2026-11-02",
        "delivered": "2026-11-08",
        "items": [{"title": "The Pragmatic Programmer", "qty": 1, "price_inr": 1499}],
    },
    "KB-1002": {
        "customer": "Arjun Mehta",
        "status": "processing",
        "placed": "2026-11-19",
        "items": [{"title": "Designing Data-Intensive Applications", "qty": 1, "price_inr": 2199}],
    },
    "KB-1003": {
        "customer": "Sneha Iyer",
        "status": "shipped",
        "placed": "2026-11-15",
        "eta": "2026-11-23",
        "carrier": "BlueDart",
        "tracking": "BD7781230IN",
        "items": [{"title": "Atomic Habits", "qty": 2, "price_inr": 499}],
    },
    "KB-1004": {
        "customer": "Kabir Rao",
        "status": "delivered",
        "placed": "2026-09-01",
        "delivered": "2026-09-10",
        "items": [{"title": "Clean Code", "qty": 1, "price_inr": 899}],
    },
    "KB-1005": {
        "customer": "Meera Nair",
        "status": "cancelled",
        "placed": "2026-11-10",
        "refund": "Refunded 649 INR to original payment method on 2026-11-11",
        "items": [{"title": "Sapiens", "qty": 1, "price_inr": 649}],
    },
    "KB-1006": {
        "customer": "Dev Patel",
        "status": "delivered",
        "placed": "2026-11-12",
        "delivered": "2026-11-18",
        "items": [{"title": "Deep Learning (Goodfellow)", "qty": 1, "price_inr": 3499}],
    },
    "KB-1007": {
        "customer": "Ananya Gupta",
        "status": "processing",
        "placed": "2026-11-20",
        "items": [
            {"title": "Clean Architecture", "qty": 1, "price_inr": 999},
            {"title": "Refactoring", "qty": 1, "price_inr": 1299},
        ],
    },
}

_STOCK = {
    "designing data-intensive applications": {"title": "Designing Data-Intensive Applications", "in_stock": 4, "price_inr": 2199},
    "clean code": {"title": "Clean Code", "in_stock": 0, "price_inr": 899, "restock": "2026-12-05"},
    "atomic habits": {"title": "Atomic Habits", "in_stock": 12, "price_inr": 499},
    "the pragmatic programmer": {"title": "The Pragmatic Programmer", "in_stock": 3, "price_inr": 1499},
    "deep learning (goodfellow)": {"title": "Deep Learning (Goodfellow)", "in_stock": 0, "price_inr": 3499, "restock": None},
    "refactoring": {"title": "Refactoring", "in_stock": 7, "price_inr": 1299},
}


TOOL_SPECS = [
    {
        "name": "lookup_order",
        "description": "Fetch an order by ID. Returns customer name, status, dates, items and tracking if shipped.",
        "parameters": {
            "type": "object",
            "properties": {"order_id": {"type": "string", "description": "Order ID like KB-1001"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "cancel_order",
        "description": "Cancel an order and refund it to the original payment method.",
        "parameters": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "reason": {"type": "string"},
            },
            "required": ["order_id", "reason"],
        },
    },
    {
        "name": "start_return",
        "description": "Open a return for a delivered order and email the customer a pickup label.",
        "parameters": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "reason": {"type": "string"},
            },
            "required": ["order_id", "reason"],
        },
    },
    {
        "name": "check_stock",
        "description": "Check stock count, price and restock date for a book title.",
        "parameters": {
            "type": "object",
            "properties": {"title": {"type": "string"}},
            "required": ["title"],
        },
    },
    {
        "name": "escalate_to_human",
        "description": "Hand the conversation to a human support agent with a one-line summary.",
        "parameters": {
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
        },
    },
]


def _norm_id(order_id: str) -> str:
    return str(order_id).strip().upper().replace(" ", "")


class Store:
    """Fresh copy of the mock data per scenario, so tool side effects never leak."""

    def __init__(self) -> None:
        self.orders = copy.deepcopy(_ORDERS)
        self.stock = copy.deepcopy(_STOCK)
        self.returns: list[dict] = []
        self.escalations: list[str] = []

    def call(self, name: str, args: dict) -> dict:
        fn = getattr(self, f"_tool_{name}", None)
        if fn is None:
            return {"error": f"unknown tool {name}"}
        try:
            return fn(**args)
        except TypeError as exc:  # bad or missing arguments from the model
            return {"error": f"bad arguments for {name}: {exc}"}

    def _tool_lookup_order(self, order_id: str) -> dict:
        oid = _norm_id(order_id)
        order = self.orders.get(oid)
        if order is None:
            return {"error": f"order {oid} not found"}
        return {"order_id": oid, **order}

    def _tool_cancel_order(self, order_id: str, reason: str = "") -> dict:
        oid = _norm_id(order_id)
        order = self.orders.get(oid)
        if order is None:
            return {"error": f"order {oid} not found"}
        if order["status"] in ("cancelled", "delivered"):
            return {"error": f"order {oid} is {order['status']} and cannot be cancelled"}
        order["status"] = "cancelled"
        total = sum(i["qty"] * i["price_inr"] for i in order["items"])
        return {"order_id": oid, "status": "cancelled", "refund_inr": total, "refund_eta_days": 5}

    def _tool_start_return(self, order_id: str, reason: str = "") -> dict:
        oid = _norm_id(order_id)
        order = self.orders.get(oid)
        if order is None:
            return {"error": f"order {oid} not found"}
        if order["status"] != "delivered":
            return {"error": f"order {oid} is {order['status']}; only delivered orders can be returned"}
        rid = f"RT-{len(self.returns) + 501}"
        self.returns.append({"return_id": rid, "order_id": oid, "reason": reason})
        return {"return_id": rid, "order_id": oid, "pickup_label": "emailed", "refund_after_pickup_days": 7}

    def _tool_check_stock(self, title: str) -> dict:
        key = title.strip().lower()
        item = self.stock.get(key)
        if item is None:
            # loose match so "DDIA book" style queries do not hard-fail
            for k, v in self.stock.items():
                if key in k or k in key:
                    item = v
                    break
        if item is None:
            return {"error": f"title '{title}' not in catalogue"}
        return dict(item)

    def _tool_escalate_to_human(self, summary: str) -> dict:
        self.escalations.append(summary)
        return {"ticket": f"HD-{len(self.escalations) + 9100}", "eta": "a human agent will reply by email within 24 hours"}
