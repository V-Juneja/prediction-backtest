"""F0: the already de-vigged snapshot market probability."""

from pp.forecasters.base import register
from pp.scoring import clip_prob


@register("f0_market")
class MarketForecaster:
    def fit(self, history):
        return self

    def predict(self, current):
        return clip_prob(current["market_p"])
