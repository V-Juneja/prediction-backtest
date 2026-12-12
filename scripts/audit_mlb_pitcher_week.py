"""Offline fixed-week pitcher source audit entry point."""

from scripts.audit_mlb_pitcher_history import audit


if __name__ == "__main__":
    audit(week=True)
