"""Run: python examples/execution_risk.py (after pip install -e .)."""
import json

from pp.research.execution import Book, sequential_fok

# Hypothetical depth scenarios. These are not Kalshi historical books.
scenarios = {
    'both_books_have_depth': [Book(1, ((.45, 100),)), Book(2, ((.50, 100),))],
    'second_leg_loses_depth': [Book(1, ((.45, 100),)), Book(2, ((.50, 99),))],
    'no_second_book_evidence': [Book(1, ((.45, 100),)), None],
}
for name, books in scenarios.items():
    result = sequential_fok(books, [.45, .50], 100, [1, 2])
    print(name)
    print(json.dumps(result, indent=2))
