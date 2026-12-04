"""Share out limited cash among the buys of one morning.

If every buy fits, all run in full. If not, every buy is cut by the same
fraction and rounded down to whole shares. No stock is favoured, so the
result does not depend on the order the orders arrive in.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Protocol, TypeVar


class Quoted(Protocol):
    quantity: int

    @property
    def cash_needed(self) -> float: ...


Q = TypeVar("Q", bound=Quoted)

_MAX_SHRINK_STEPS = 50
_SHRINK = 0.999


def fund_buys(
    quotes: Sequence[Q],
    cash: float,
    requote: Callable[[Q, int], Q | None],
) -> list[Q | None]:
    """Return, for each input quote and in the same order, the quote to run,
    or None if the scaled share count is zero. The sum of cash_needed of the
    returned quotes never exceeds `cash`.

    `requote(quote, n)` must return the same order priced for n shares.
    """
    total = math.fsum(q.cash_needed for q in quotes)
    if total <= cash:
        return list(quotes)
    if cash <= 0:
        return [None] * len(quotes)

    factor = cash / total
    for _ in range(_MAX_SHRINK_STEPS):
        scaled: list[Q | None] = []
        for q in quotes:
            shares = math.floor(q.quantity * factor)
            scaled.append(requote(q, shares) if shares > 0 else None)
        spent = math.fsum(s.cash_needed for s in scaled if s is not None)
        if spent <= cash:
            return scaled
        factor *= _SHRINK  # costs are not perfectly proportional; shrink a little
    return [None] * len(quotes)