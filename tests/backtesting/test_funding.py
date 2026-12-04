import random
from dataclasses import dataclass, replace

from backtest.funding import fund_buys


@dataclass(frozen=True)
class FakeQuote:
    symbol: str
    quantity: int
    price: float

    @property
    def cash_needed(self) -> float:
        return self.quantity * self.price * 1.01   # 1% costs


def requote(quote, shares):
    return replace(quote, quantity=shares)


def quantities(quotes, funded):
    return {q.symbol: (f.quantity if f else 0) for q, f in zip(quotes, funded)}


def test_everything_runs_in_full_when_cash_is_enough():
    quotes = [FakeQuote("A", 5, 100.0), FakeQuote("B", 5, 100.0)]  # needs 1010
    assert fund_buys(quotes, 1010.0, requote) == quotes


def test_two_equal_buys_share_cash_equally():
    # Each wants 8 @ 100 = 808. Total 1616, cash 1000, factor 0.6188.
    # 8 * 0.6188 = 4.95 -> 4 shares each, costing 404 each = 808.
    quotes = [FakeQuote("A", 8, 100.0), FakeQuote("B", 8, 100.0)]
    assert quantities(quotes, fund_buys(quotes, 1000.0, requote)) == {"A": 4, "B": 4}


def test_unequal_buys_scale_by_the_same_fraction():
    # Total (500+600+1000)*1.01 = 2121; factor 1500/2121 = 0.7072.
    # A 10->7, B 20->14, C 5->3.
    quotes = [FakeQuote("A", 10, 50.0), FakeQuote("B", 20, 30.0), FakeQuote("C", 5, 200.0)]
    expected = {"A": 7, "B": 14, "C": 3}
    assert quantities(quotes, fund_buys(quotes, 1500.0, requote)) == expected


def test_input_order_does_not_change_who_gets_what():
    quotes = [FakeQuote("A", 10, 50.0), FakeQuote("B", 20, 30.0), FakeQuote("C", 5, 200.0)]
    forward = quantities(quotes, fund_buys(quotes, 1500.0, requote))
    backward = list(reversed(quotes))
    assert quantities(backward, fund_buys(backward, 1500.0, requote)) == forward


def test_too_little_cash_buys_nothing():
    quotes = [FakeQuote("A", 8, 100.0), FakeQuote("B", 8, 100.0)]
    assert fund_buys(quotes, 50.0, requote) == [None, None]


def test_zero_cash_buys_nothing():
    assert fund_buys([FakeQuote("A", 8, 100.0)], 0.0, requote) == [None]


def test_never_overspends():
    rng = random.Random(7)
    for _ in range(300):
        quotes = [
            FakeQuote(f"S{i}", rng.randint(1, 500), rng.uniform(10, 3000))
            for i in range(rng.randint(1, 15))
        ]
        cash = rng.uniform(0, 400_000)
        funded = fund_buys(quotes, cash, requote)
        spent = sum(f.cash_needed for f in funded if f is not None)
        assert spent <= cash + 1e-9