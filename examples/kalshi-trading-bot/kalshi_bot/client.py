"""Thin Kalshi REST client (trade-api v2).

Market-data endpoints are public. Order endpoints need an API key id plus an
RSA private key; requests are signed with RSA-PSS as Kalshi requires.
"""
from __future__ import annotations

import base64
import os
import time
from typing import Any, Iterator

import requests

PROD_URL = "https://api.elections.kalshi.com/trade-api/v2"
DEMO_URL = "https://demo-api.kalshi.co/trade-api/v2"
RETRIES = 40   # rate limits (429) and 5xx back off exponentially, capped at 30s


class KalshiError(RuntimeError):
    pass


class KalshiClient:
    def __init__(
        self,
        base_url: str = PROD_URL,
        key_id: str | None = None,
        private_key_path: str | None = None,
        min_interval: float = 0.12,
        timeout: float = 30.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.key_id = key_id or os.environ.get("KALSHI_API_KEY_ID")
        self._key_path = private_key_path or os.environ.get("KALSHI_PRIVATE_KEY_PATH")
        self._private_key = None
        self.min_interval = min_interval
        self.timeout = timeout
        self._last_call = 0.0
        self.session = requests.Session()

    # ---- auth -----------------------------------------------------------
    @property
    def can_trade(self) -> bool:
        return bool(self.key_id and self._key_path)

    def _load_key(self):
        if self._private_key is None:
            from cryptography.hazmat.primitives import serialization

            with open(self._key_path, "rb") as fh:
                self._private_key = serialization.load_pem_private_key(fh.read(), password=None)
        return self._private_key

    def _auth_headers(self, method: str, path: str) -> dict[str, str]:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding

        ts = str(int(time.time() * 1000))
        # Signature covers timestamp + METHOD + path (no query string).
        full_path = requests.utils.urlparse(self.base_url + path).path
        msg = (ts + method.upper() + full_path).encode()
        sig = self._load_key().sign(
            msg,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )
        return {
            "KALSHI-ACCESS-KEY": self.key_id,
            "KALSHI-ACCESS-TIMESTAMP": ts,
            "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode(),
        }

    # ---- transport ------------------------------------------------------
    def _request(self, method: str, path: str, params=None, body=None, auth=False) -> dict:
        url = self.base_url + path
        for attempt in range(RETRIES):
            wait = self.min_interval - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            headers = self._auth_headers(method, path) if auth else {}
            try:
                resp = self.session.request(
                    method, url, params=params, json=body, headers=headers, timeout=self.timeout
                )
            except requests.RequestException as exc:
                # Never blindly resend an order: the first attempt may have landed.
                if method != "GET" or attempt == RETRIES - 1:
                    raise KalshiError(f"{method} {path}: {exc}") from exc
                time.sleep(min(2**attempt, 20))
                continue
            finally:
                self._last_call = time.monotonic()
            if resp.status_code == 429:
                # Token bucket (x-ratelimit-*): it refills within a few seconds, so a short
                # fixed pause beats exponential backoff. Does not count against retries much.
                time.sleep(0.35 + 0.15 * min(attempt, 10))
                continue
            if resp.status_code >= 500 and method == "GET":
                time.sleep(min(0.5 * 2**attempt, 30))
                continue
            if resp.status_code >= 400:
                raise KalshiError(f"{method} {path} -> {resp.status_code}: {resp.text[:300]}")
            return resp.json() if resp.content else {}
        raise KalshiError(f"{method} {path}: retries exhausted")

    def get(self, path: str, **params) -> dict:
        return self._request("GET", path, params={k: v for k, v in params.items() if v is not None})

    def paginate(self, path: str, key: str, max_pages: int = 10_000, **params) -> Iterator[dict]:
        cursor = None
        for _ in range(max_pages):
            data = self.get(path, cursor=cursor, **params)
            yield from data.get(key) or []
            cursor = data.get("cursor")
            if not cursor:
                return

    # ---- market data (public) ------------------------------------------
    def exchange_status(self) -> dict:
        return self.get("/exchange/status")

    def markets(self, **params) -> Iterator[dict]:
        params.setdefault("limit", 1000)
        return self.paginate("/markets", "markets", **params)

    def market(self, ticker: str) -> dict:
        return self.get(f"/markets/{ticker}")["market"]

    def series(self, ticker: str) -> dict:
        return self.get(f"/series/{ticker}")["series"]

    def orderbook(self, ticker: str, depth: int = 10) -> dict:
        return self.get(f"/markets/{ticker}/orderbook", depth=depth)["orderbook_fp"]

    def trades(self, ticker: str, **params) -> Iterator[dict]:
        params.setdefault("limit", 1000)
        return self.paginate("/markets/trades", "trades", ticker=ticker, **params)

    def candlesticks(self, tickers: list[str], start_ts: int, end_ts: int, period: int = 60) -> dict[str, list]:
        """Batch candlesticks; period is 1, 60 or 1440 minutes."""
        data = self.get(
            "/markets/candlesticks",
            market_tickers=",".join(tickers),
            start_ts=start_ts,
            end_ts=end_ts,
            period_interval=period,
        )
        return {m["market_ticker"]: m.get("candlesticks") or [] for m in data.get("markets", [])}

    # ---- trading (signed) ----------------------------------------------
    def balance(self) -> dict:
        return self._request("GET", "/portfolio/balance", auth=True)

    def positions(self) -> dict:
        return self._request("GET", "/portfolio/positions", auth=True)

    def create_order(self, ticker: str, side: str, count: float, price: float,
                     client_order_id: str, time_in_force: str = "fill_or_kill") -> dict:
        """Buy `count` contracts of `side` ('yes'/'no') at a limit of `price` dollars.

        Uses Create Order V2 (POST /portfolio/events/orders), which quotes everything
        from the YES side: buying YES is a `bid`; buying NO at p is an `ask` at 1 - p.
        """
        yes_price = price if side == "yes" else 1.0 - price
        body = {
            "ticker": ticker,
            "side": "bid" if side == "yes" else "ask",
            "count": f"{count:.2f}",
            "price": f"{yes_price:.4f}",
            "client_order_id": client_order_id,
            "time_in_force": time_in_force,
            "self_trade_prevention_type": "taker_at_cross",
        }
        return self._request("POST", "/portfolio/events/orders", body=body, auth=True)
