"""Payment gateway adapters.

MockGateway   replays the synthetic Razorpay payments in memory (default, offline, deterministic).
RazorpayGateway talks to the real Razorpay API with test-mode keys (rzp_test_...).
Both expose the same three calls FeeLoop needs: fetch_payment, capture, refund.
"""
from __future__ import annotations

import json
from pathlib import Path

import requests


class GatewayError(Exception):
    def __init__(self, message: str, transient: bool = False):
        super().__init__(message)
        self.transient = transient


class MockGateway:
    name = "mock"

    def __init__(self, payments_file: str | Path):
        self.payments = {p["id"]: dict(p) for p in json.loads(Path(payments_file).read_text())}
        self.refunds: list[dict] = []
        self.failures: dict[str, list] = {}  # ref -> ["transient", n] or ["permanent"]
        self.calls = 0

    def inject_failure(self, ref: str, kind: str, times: int = 1):
        self.failures[ref] = [kind, times]

    def _maybe_fail(self, ref: str, op: str):
        f = self.failures.get(ref)
        if not f:
            return
        if f[0] == "permanent":
            raise GatewayError(f"BAD_REQUEST_ERROR: {op} not allowed for {ref} (simulated)", transient=False)
        if f[1] > 0:
            f[1] -= 1
            raise GatewayError(f"SERVER_ERROR: gateway timeout on {op} (simulated)", transient=True)

    def fetch_payment(self, ref: str) -> dict:
        self.calls += 1
        if ref not in self.payments:
            raise GatewayError(f"payment {ref} not found")
        return dict(self.payments[ref])

    def capture(self, ref: str, amount_paise: int) -> dict:
        self.calls += 1
        self._maybe_fail(ref, "capture")
        p = self.payments[ref]
        if p["status"] != "authorized":
            raise GatewayError(f"payment {ref} is {p['status']}, cannot capture")
        if amount_paise != p["amount"]:
            raise GatewayError("capture amount must equal authorised amount")
        p["status"], p["captured"] = "captured", True
        return dict(p)

    def refund(self, ref: str, amount_paise: int, receipt: str, notes: dict) -> dict:
        self.calls += 1
        self._maybe_fail(ref, "refund")
        p = self.payments[ref]
        if p["status"] not in ("captured", "refunded") or amount_paise + p.get("amount_refunded", 0) > p["amount"]:
            raise GatewayError(f"refund of {amount_paise} paise not allowed on {ref}")
        p["amount_refunded"] = p.get("amount_refunded", 0) + amount_paise
        p["refund_status"] = "full" if p["amount_refunded"] == p["amount"] else "partial"
        rf = {"id": f"rfnd_mock{len(self.refunds) + 1:06d}", "entity": "refund", "payment_id": ref,
              "amount": amount_paise, "receipt": receipt, "notes": notes, "status": "processed"}
        self.refunds.append(rf)
        return rf


class RazorpayGateway:
    """Real Razorpay API. Use test-mode keys only for the buildathon."""
    name = "razorpay"
    BASE = "https://api.razorpay.com/v1"

    def __init__(self, key_id: str, key_secret: str, timeout: int = 20):
        if not key_id.startswith("rzp_test_"):
            raise ValueError("FeeLoop refuses to run against live keys. Use rzp_test_ keys.")
        self.auth, self.timeout, self.calls = (key_id, key_secret), timeout, 0

    def _req(self, method: str, path: str, body: dict | None = None) -> dict:
        self.calls += 1
        try:
            r = requests.request(method, self.BASE + path, auth=self.auth, json=body, timeout=self.timeout)
        except requests.RequestException as e:
            raise GatewayError(f"network error: {e}", transient=True)
        if r.status_code >= 500 or r.status_code == 429:
            raise GatewayError(f"{r.status_code}: {r.text[:200]}", transient=True)
        if r.status_code >= 400:
            raise GatewayError(f"{r.status_code}: {r.text[:200]}", transient=False)
        return r.json()

    def fetch_payment(self, ref: str) -> dict:
        return self._req("GET", f"/payments/{ref}")

    def list_payments(self, from_ts: int, to_ts: int, count: int = 100) -> list[dict]:
        out, skip = [], 0
        while True:
            page = self._req("GET", f"/payments?from={from_ts}&to={to_ts}&count={count}&skip={skip}")
            items = page.get("items", [])
            out.extend(items)
            if len(items) < count:
                return out
            skip += count

    def capture(self, ref: str, amount_paise: int) -> dict:
        return self._req("POST", f"/payments/{ref}/capture", {"amount": amount_paise, "currency": "INR"})

    def refund(self, ref: str, amount_paise: int, receipt: str, notes: dict) -> dict:
        return self._req("POST", f"/payments/{ref}/refund",
                         {"amount": amount_paise, "speed": "normal", "receipt": receipt[:40], "notes": notes})


def build_gateway(settings):
    if settings.gateway == "razorpay":
        return RazorpayGateway(settings.razorpay_key_id, settings.razorpay_key_secret)
    return MockGateway(settings.data_dir / "razorpay_payments.json")
