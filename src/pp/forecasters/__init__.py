"""As-of forecasters and deterministic no-argument factories."""

from pp.forecasters import (  # noqa: F401  # noqa: F401
    f0_market,
    f1_base_rate,
    f2_jev,
    f3_local,
    f4_nba,
    f7_consistency,
    feature_logit,
)
from pp.forecasters.base import REGISTRY, Forecaster, ForecasterUnavailable, register

__all__ = ["REGISTRY", "Forecaster", "ForecasterUnavailable", "register"]

from pp import strategy as strategy
