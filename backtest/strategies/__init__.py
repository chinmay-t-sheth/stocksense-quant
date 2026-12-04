"""Available trading strategies and factory helper."""
from __future__ import annotations

from backtest.strategies.sma_crossover import SmaCrossover
from backtest.strategy import Strategy

STRATEGIES: dict[str, type[Strategy]] = {
    "sma_crossover": SmaCrossover,
}


def build_strategy(
    name: str,
    *,
    fast: int = 20,
    slow: int = 50,
    position_pct: float = 0.10,
) -> tuple[Strategy, dict]:
    """Instantiate a named strategy and return (strategy, normalized_params)."""
    if name not in STRATEGIES:
        choices = ", ".join(sorted(STRATEGIES))
        raise ValueError(f"Unknown strategy {name!r}. Choose from: {choices}")
    strategy = SmaCrossover(fast=fast, slow=slow, position_pct=position_pct)
    params = {"fast": fast, "slow": slow, "position_pct": position_pct}
    return strategy, params
