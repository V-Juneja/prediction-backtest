"""Pinned Jev Noul adapter; live use blocked pending competing-service permission."""

import re

import numpy as np

from pp.config import get_secret
from pp.forecasters.base import ForecasterUnavailable, register
from pp.llm.budget import BudgetLedger
from pp.llm.cache import ResponseCache, canonical


class JevClient:
    def __init__(self, transport=None, *, cache=None, ledger=None):
        self._key = get_secret("JEV_API_KEY")
        self.model_version = get_secret("JEV_MODEL_VERSION") or ""
        if re.search(
            r"latest|stable|default|current|preview", self.model_version, re.IGNORECASE
        ) or not re.fullmatch(r"jev-\d+\.\d+\.\d+", self.model_version):
            raise ValueError("Jev requires a pinned model version (jev-X.Y.Z)")
        self.endpoint = (get_secret("JEV_BASE_URL") or "https://api.typesafe.ai").rstrip("/")
        if self.endpoint != "https://api.typesafe.ai":
            raise ValueError("unreviewed Jev endpoint")
        self.endpoint += "/v1/systemone"
        self.cache = cache if cache is not None else ResponseCache()
        self.ledger = ledger if ledger is not None else BudgetLedger()
        self.transport = transport

    def __repr__(self):
        return "JevClient(credentials=<redacted>)"

    def ask(self, state, question):
        body = {
            "model": self.model_version,
            "state": state,
            "questions": {"forecast": {"type": "noul", "instructions": question}},
        }
        request = {
            "provider": "jev",
            "model_version": self.model_version,
            "endpoint": self.endpoint,
            "request_body": body,
        }
        hit = self.cache.get(request)
        if hit is not None:
            return self._probability(hit["response"])
        # Whole default context cap reserved at published text pricing. Never retry
        # uncertain requests. Conservatively retain reservation even on failure.
        if len(canonical(body).encode()) > 32000:
            raise ValueError("Jev text request exceeds conservative local size limit")
        estimate = 64000 * 0.042 / 1_000_000
        self.ledger.check(estimate)
        if not self._key:
            raise ForecasterUnavailable("JEV_API_KEY is required")
        if self.transport is None:
            raise ForecasterUnavailable(
                "Jev competing-service terms require clarification; live blocked"
            )
        self.ledger.reserve(estimate)
        try:
            response = self.transport(self.endpoint, body, {"Authorization": f"Bearer {self._key}"})
        except Exception:  # noqa: BLE001 - suppress arbitrary transport credential leaks
            raise ForecasterUnavailable("Jev transport failed; reservation retained") from None
        # Reject secrets even if a faulty transport echoes them in its response.
        if self._key in canonical(response):
            raise ForecasterUnavailable("unsafe Jev response rejected")
        if response.get("model") != self.model_version:
            raise ValueError("Jev response model differs from pinned version")
        p = self._probability(response)
        try:
            self.cache.put(request, response, estimate)
        except FileExistsError:
            return self._probability(self.cache.get(request)["response"])
        return p

    @staticmethod
    def _probability(response):
        p = float(response["answers"]["forecast"]["noul"])
        if not np.isfinite(p) or not 0 <= p <= 1:
            raise ValueError("invalid Jev probability")
        return p


def forecast_text(row, with_price=False):
    text = (
        f"Question: {row['question']}\nRules: {row.get('rules_text', '')}\n"
        f"As of: {row['snapshot_ts']}\n"
    )
    if with_price:
        text += f"Market probability: {row['market_p']}\n"
    return text


@register("f2_jev")
class JevForecaster:
    requires_external = True

    def __init__(self, client=None, with_price=False):
        self.client = client
        self.with_price = with_price

    def fit(self, history):
        return self

    def predict(self, current):
        # Jev training cutoff is undisclosed: no row is certified uncontaminated.
        self.contaminated_ = np.ones(len(current), dtype=bool)
        if current.empty:
            return np.array([], dtype=float)
        if self.client is None:
            try:
                self.client = JevClient()
            except ValueError:
                raise ForecasterUnavailable("Pinned JEV_MODEL_VERSION required") from None
        return np.array(
            [
                self.client.ask(
                    forecast_text(row, self.with_price),
                    "Will this contract resolve YES? Use only information as of the date.",
                )
                for _, row in current.iterrows()
            ]
        )


@register("f2_jev_with_price")
def with_price():
    model = JevForecaster(with_price=True)
    model.name = "f2_jev_with_price"
    return model


with_price.requires_external = True
