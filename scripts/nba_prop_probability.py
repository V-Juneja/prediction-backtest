"""Discrete point distributions and conservative unknown no-play settlement bounds."""

import math

from scipy.stats import nbinom, poisson


def tail(mean, fano, threshold):
    if not (math.isfinite(mean) and mean >= 0 and math.isfinite(fano) and fano >= 1):
        raise ValueError("Finite nonnegative mean and Fano >= 1 required")
    if not isinstance(threshold, int) or isinstance(threshold, bool) or threshold < 1:
        raise ValueError("Positive integer at-least threshold required")
    if mean == 0:
        return 0.0
    if fano <= 1 + 1e-12:
        return float(poisson.sf(threshold - 1, mean))
    return float(nbinom.sf(threshold - 1, mean / (fano - 1), 1 / fano))


def lower_payoffs(playing_probability, conditional_stat_probability):
    p, s = playing_probability, conditional_stat_probability
    if not all(math.isfinite(x) and 0 <= x <= 1 for x in (p, s)):
        raise ValueError("Probabilities must be finite and bounded")
    # On no entry, q may be any YES fair-price payout in [0,1].
    # The minimizers differ by side; NO is not 1 - the YES lower bound.
    return {"yes": p * s, "no": p * (1 - s)}


def expected_minutes(conditional_means, probabilities):
    if set(conditional_means) != set(probabilities):
        raise ValueError("Role and playing-probability identities differ")
    if any(not math.isfinite(m) or not 0 <= m <= 48 for m in conditional_means.values()) or any(not math.isfinite(p) or not 0 <= p <= 1 for p in probabilities.values()):
        raise ValueError("Invalid conditional role inputs")
    capacity = sum(48 * probabilities[player] for player, m in conditional_means.items() if m > 0)
    if capacity < 240 - 1e-9:
        raise ValueError("Insufficient probability-weighted team minute capacity")
    positive = [m for player, m in conditional_means.items() if m > 0 and probabilities[player] > 0]
    lower, upper = 0.0, 48 / min(positive)
    for _ in range(100):
        scale = (lower + upper) / 2
        total = sum(probabilities[player] * min(48, scale * m) for player, m in conditional_means.items())
        if total < 240:
            lower = scale
        else:
            upper = scale
    return {player: probabilities[player] * min(48, upper * m) for player, m in conditional_means.items()}
