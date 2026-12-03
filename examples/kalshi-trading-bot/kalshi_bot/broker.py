"""Order execution: a paper broker (default) and a live Kalshi broker."""
from __future__ import annotations

import json
import os
import time
import uuid

from .client import KalshiClient
from .fees import taker_fee


class PaperBroker:
    """Simulated account. Fills at the real displayed ask, capped by real displayed size."""

    def __init__(self, path: str, starting_cash: float = 1000.0):
        self.path = path
        if os.path.exists(path):
            with open(path) as fh:
                self.state = json.load(fh)
        else:
            self.state = {"cash": starting_cash, "start_cash": starting_cash, "positions": {}, "closed": []}

    def save(self):
        tmp = self.path + ".tmp"
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(tmp, "w") as fh:
            json.dump(self.state, fh, indent=1)
        os.replace(tmp, self.path)

    @property
    def cash(self) -> float:
        return self.state["cash"]

    @property
    def positions(self) -> dict:
        return self.state["positions"]

    def buy(self, ticker: str, side: str, count: int, price: float, meta: dict) -> int:
        fee = taker_fee(price, count, meta.get("fee_multiplier") or 1.0)
        cost = count * price + fee
        if count <= 0 or cost > self.cash:
            return 0
        self.state["cash"] -= cost
        self.positions[ticker] = {"side": side, "count": count, "price": price, "fee": fee,
                                  "cost": cost, "opened": time.time(), **meta}
        self.save()
        return count

    def settle(self, ticker: str, result: str) -> float:
        pos = self.positions.pop(ticker)
        payout = pos["count"] * (1.0 if result == pos["side"] else 0.0)
        self.state["cash"] += payout
        pnl = payout - pos["cost"]
        self.state["closed"].append({"ticker": ticker, **pos, "result": result, "pnl": pnl, "closed": time.time()})
        self.save()
        return pnl


class LiveBroker(PaperBroker):
    """Sends real fill-or-kill limit orders. Position bookkeeping mirrors PaperBroker
    in a local file; cash is read from the exchange."""

    def __init__(self, client: KalshiClient, path: str):
        if not client.can_trade:
            raise SystemExit("live trading needs KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY_PATH")
        self.client = client
        super().__init__(path, starting_cash=self._exchange_cash())
        self.state["cash"] = self._exchange_cash()

    def _exchange_cash(self) -> float:
        b = self.client.balance()
        if "balance_dollars" in b:
            return float(b["balance_dollars"])
        return b["balance"] / 100.0          # legacy shape: integer cents

    def buy(self, ticker: str, side: str, count: int, price: float, meta: dict) -> int:
        fee = taker_fee(price, count, meta.get("fee_multiplier") or 1.0)
        if count <= 0 or count * price + fee > self.cash:
            return 0
        # Fill-or-kill at our limit: we either get the backtested price or nothing.
        resp = self.client.create_order(ticker, side, count, price, str(uuid.uuid4()))
        order = resp.get("order") or resp
        filled = int(float(order.get("fill_count") or 0))
        if filled <= 0:
            return 0
        fee = taker_fee(price, filled, meta.get("fee_multiplier") or 1.0)
        self.positions[ticker] = {"side": side, "count": filled, "price": price, "fee": fee,
                                  "cost": filled * price + fee, "opened": time.time(),
                                  "order_id": order.get("order_id"), **meta}
        self.state["cash"] = self._exchange_cash()
        self.save()
        return filled

    def settle(self, ticker: str, result: str) -> float:
        pnl = super().settle(ticker, result)
        self.state["cash"] = self._exchange_cash()
        self.save()
        return pnl
