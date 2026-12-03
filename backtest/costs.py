"""Trading cost model for NSE equity delivery trades.

Rates are settings, not facts of nature: they change, and brokers differ.
Defaults follow a Zerodha-style delivery account as published in Dec 2026.
Slippage is NOT here; the broker adds it to the price.
"""
from __future__ import annotations

from dataclasses import dataclass

from backtest.models import Side


@dataclass(frozen=True)
class CostModel:
    brokerage_pct: float = 0.0        # fraction of trade value
    brokerage_flat: float = 0.0       # rupees per order
    stt_rate: float = 0.001           # 0.1%, buy and sell
    stamp_buy_rate: float = 0.00015   # 0.015%, buy only
    exchange_txn_rate: float = 0.0000307  # 0.00307% NSE
    sebi_rate: float = 0.000001       # Rs 10 per crore
    ipft_rate: float = 0.000000001    # sources disagree; effect is negligible
    gst_rate: float = 0.18            # on brokerage + SEBI + exchange + IPFT
    dp_charge_sell: float = 15.34     # rupees per sell, GST already included
    as_of: str = "2026-12-03"         # when these defaults were checked

    @classmethod
    def zero(cls) -> "CostModel":
        """No costs at all. Results made with this must be labelled."""
        return cls(
            brokerage_pct=0.0, brokerage_flat=0.0, stt_rate=0.0,
            stamp_buy_rate=0.0, exchange_txn_rate=0.0, sebi_rate=0.0,
            ipft_rate=0.0, gst_rate=0.0, dp_charge_sell=0.0,
        )

    def breakdown(self, side: Side, value: float) -> dict[str, float]:
        """Each charge, in rupees, for one trade of the given value."""
        if value <= 0:
            raise ValueError("Trade value must be positive")

        brokerage = value * self.brokerage_pct + self.brokerage_flat
        exchange = value * self.exchange_txn_rate
        sebi = value * self.sebi_rate
        ipft = value * self.ipft_rate
        return {
            "brokerage": brokerage,
            "stt": value * self.stt_rate,
            "stamp_duty": value * self.stamp_buy_rate if side is Side.BUY else 0.0,
            "exchange_txn": exchange,
            "sebi": sebi,
            "ipft": ipft,
            "gst": self.gst_rate * (brokerage + exchange + sebi + ipft),
            "dp_charge": self.dp_charge_sell if side is Side.SELL else 0.0,
        }

    def total(self, side: Side, value: float) -> float:
        return sum(self.breakdown(side, value).values())