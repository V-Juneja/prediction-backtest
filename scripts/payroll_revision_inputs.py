"""Exact revision arithmetic between two published monthly level snapshots."""

from decimal import Decimal
from itertools import pairwise

from scripts.extract_cpi_vintages import shift


def combined_revision(current, previous, target):
    months = [shift(target, -lag) for lag in (1, 2, 3)]
    if any(
        source.get(month) in (None, "", ".") for source in (current, previous) for month in months
    ):
        return None
    a, b = [{month: Decimal(source[month]) for month in months} for source in (current, previous)]
    if any(not value.is_finite() or value <= 0 for source in (a, b) for value in source.values()):
        raise ValueError("Positive finite payroll levels required")
    recent, _, base = months
    # Sum of the two revised monthly changes, not change in a level or
    # comparison to each month's unrelated first published estimate.
    return str((a[recent] - a[base]) - (b[recent] - b[base]))


def monthly_changes(observations, target):
    months = [shift(target, -lag) for lag in (1, 2, 3, 4)]
    if any(observations.get(month) in (None, "", ".") for month in months):
        return None
    levels = [Decimal(observations[month]) for month in months]
    if any(not value.is_finite() or value <= 0 for value in levels):
        raise ValueError("Positive finite payroll levels required")
    return [float(a - b) for a, b in pairwise(levels)]
