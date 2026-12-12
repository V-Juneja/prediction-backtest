"""Deterministic, as-of forecaster interface and factory registry."""

from collections.abc import Callable
from typing import Protocol, Self

import numpy as np
import pandas as pd


class Forecaster(Protocol):
    name: str

    def fit(self, history: pd.DataFrame) -> Self: ...

    def predict(self, current: pd.DataFrame) -> np.ndarray: ...


REGISTRY: dict[str, Callable[[], Forecaster]] = {}


def register(name):
    """Register a no-argument factory, rejecting accidental name collisions."""
    def decorator(factory):
        if name in REGISTRY:
            raise ValueError(f"duplicate forecaster: {name}")
        REGISTRY[name] = factory
        factory.name = name
        return factory
    return decorator


class ForecasterUnavailable(RuntimeError):
    """Missing credentials, optional dependencies, provenance, or permitted data."""
