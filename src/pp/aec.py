"""Adaptive Edge Control, ported from the user's ~/aec-research project.

Attribution: /Users/vj/aec-research/code/aec/adaptive_edge_control.py,
AdaptiveEdgeControl (v18 defaults). Equations and parameter names are preserved;
validation, multiplier(), and history() are added. The source is unmodified.
"""

import math


class AdaptiveEdgeControl:
    """Faithful port of ~/aec-research/code/aec/adaptive_edge_control.py.

    Update on resolution only: completed after-cost excess returns from the
    unmodified full-size shadow ledger and that ledger's gross exposure drive
    the next period's multiplier. Updating with an outcome at bet placement
    instead of resolution is lookahead. Do not feed exposure-scaled returns back
    into the controller. Aggregate simultaneous resolutions before updating if
    reproducing the original period-based protocol.

    The readable source uses homeostasis, threat/shield, and viability loops,
    rather than the fallback EWMA-z controller. Its original update(r, gross)
    signature, parameters, and default full exposure during warmup are retained.
    History rows are (active_count, risk_normalized_ewma_mean, viability_z,
    multiplier); viability_z uses the original fixed EWMA effective sample size.
    """

    def __init__(
        self,
        hfast: float = 0.12,
        hslow: float = 0.004,
        gmax: float = 1.0,
        fast: float = 0.05,
        slow: float = 0.002,
        h: float = 48.0,
        k: float = 0.02,
        rho: float = 0.5,
        soft: float = 0.5,
        vrate: float = 1 / 252,
        t_off: float = -2.0,
        width: float = 1.0,
        warm: int = 64,
    ) -> None:
        parameters = {
            "hfast": hfast,
            "hslow": hslow,
            "gmax": gmax,
            "fast": fast,
            "slow": slow,
            "h": h,
            "k": k,
            "rho": rho,
            "soft": soft,
            "vrate": vrate,
            "t_off": t_off,
            "width": width,
            "warm": warm,
        }
        if not all(math.isfinite(v) for v in parameters.values()):
            raise ValueError("AEC parameters must be finite")
        if any(
            not 0 < parameters[name] <= 1 for name in ("hfast", "hslow", "fast", "slow", "vrate")
        ):
            raise ValueError("AEC learning rates must be in (0, 1]")
        if not 0 <= gmax <= 1 or not 0 <= soft <= 1 or not 0 <= rho <= 1:
            raise ValueError("gmax, soft, and rho must be in [0, 1]")
        if (
            h <= 0
            or width <= 0
            or k < 0
            or isinstance(warm, bool)
            or not isinstance(warm, int)
            or warm < 0
        ):
            raise ValueError("need h/width > 0, k >= 0, and nonnegative integer warm")
        self.p = parameters
        self.v = self.vs = 0.0
        self.nh = 0
        self.gh = 1.0
        self.mf = self.ms = 0.0
        self.nt = 0
        self.L = self.R = 0.0
        self.shield = False
        self.softv = 0.0
        self.vv = self.m = 0.0
        self.nv = 0
        self.gv = 1.0
        self.mult = 1.0
        self._history: list[tuple[int, float, float, float]] = []

    def update(self, r: float, gross: float) -> float:
        """Observe a resolved shadow-ledger excess return and gross exposure."""
        if not math.isfinite(r) or not math.isfinite(gross) or gross < 0:
            raise ValueError("r must be finite; gross must be finite and nonnegative")
        if gross > 1e-9 and not math.isfinite(r * r):
            raise ValueError("squared return must be finite")
        p = self.p
        if gross > 1e-9:
            self.nh += 1
            x2 = r * r
            self.v = (
                self.v + (x2 - self.v) / self.nh
                if self.nh <= 20
                else (1 - p["hfast"]) * self.v + p["hfast"] * x2
            )
            self.vs = self.v if self.nh <= 60 else (1 - p["hslow"]) * self.vs + p["hslow"] * x2
            if self.nh > 60:
                self.gh = min(
                    max(math.sqrt(max(self.vs, 1e-12) / max(self.v, 1e-12)), 0.0), p["gmax"]
                )
            self.nv += 1
            self.vv = (
                self.vv + (x2 - self.vv) / self.nv if self.nv <= 20 else 0.98 * self.vv + 0.02 * x2
            )
            if self.nv > 20:
                self.m = (1 - p["vrate"]) * self.m + p["vrate"] * r / max(math.sqrt(self.vv), 1e-6)
            if self.nv > 60:
                self.gv = min(
                    max(
                        (self.m / math.sqrt(p["vrate"] / (2 - p["vrate"])) - p["t_off"])
                        / p["width"],
                        0.0,
                    ),
                    1.0,
                )
            x = r / max(math.sqrt(max(self.v, 1e-12)), 1e-6) * 0.01
            sig = 0.01
            self.mf = (1 - p["fast"]) * self.mf + p["fast"] * x
            if not (self.L > 0 or self.shield):
                self.ms = (1 - p["slow"]) * self.ms + p["slow"] * x
            self.nt += 1
            gap = (self.ms - self.mf) / sig
            self.L = max(0.0, self.L + gap - p["k"])
            self.R = max(0.0, self.R + self.mf / sig - p["k"])
            start = not self.shield and self.nt >= p["warm"] and self.L >= p["h"]
            end = self.shield and self.R >= p["rho"] * p["h"]
            self.shield = (self.shield or start) and not end
            if start or end:
                self.L = 0.0
                self.R = 0.0
            self.softv = (
                p["soft"] * min(max(self.L / p["h"], 0.0), 1.0) if self.nt >= p["warm"] else 0.0
            )
        trust = 0.0 if self.shield else 1 - self.softv
        self.mult = self.gh * trust * self.gv
        z = self.m / math.sqrt(p["vrate"] / (2 - p["vrate"]))
        self._history.append((self.nv, self.m, z, self.mult))
        return self.mult

    def multiplier(self) -> float:
        """Return the multiplier for the next exposure decision, in [0, 1]."""
        return self.mult

    def history(self) -> list[tuple[int, float, float, float]]:
        """Return a copy of the history, including inactive-period observations."""
        return self._history.copy()


AdaptiveInstinct = AdaptiveEdgeControl
