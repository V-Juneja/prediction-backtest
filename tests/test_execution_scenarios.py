import pytest

from pp.research.execution import Book, sequential_fok


def test_bundle_is_not_atomic_when_second_book_loses_depth():
    r = sequential_fok([Book(1, ((.4, 100),)), Book(2, ((.5, 99),))],
                       [.4, .5], 100, [1, 2])
    assert r['unhedged'] and not r['all_legs_filled']
    assert len(r['fills']) == 1 and r['realized_profit'] is None


def test_price_limit_and_walked_depth():
    r = sequential_fok([Book(1, ((.42, 60), (.4, 40), (.8, 100)))], [.42], 100, [1])
    assert r['all_legs_filled']
    assert r['fills'][0]['cost_before_fees'] == pytest.approx(41.2)
    assert not sequential_fok([Book(1, ((.42, 60), (.4, 40)))], [.4], 100, [1])['fills']


@pytest.mark.parametrize('book', [None, Book(3, ((.4, 100),)), Book(0, ((.4, 100),))])
def test_missing_future_and_stale_depth_cannot_fill(book):
    assert not sequential_fok([book], [.4], 100, [2], max_age=1)['fills']


def test_invalid_inputs_fail_closed():
    with pytest.raises(ValueError):
        Book(0, ((.4, -1),))
    with pytest.raises(ValueError):
        sequential_fok([Book(0, ((.4, 100),))], [.4], 0, [0])
