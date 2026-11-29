"""Deterministic Nautilus strategy for AetherAI NVDA Trend-Momentum.

The trade decision is fully reconstructable from historical bars:
  * three exponential moving averages (fast / slow / context) define a regime,
  * a fast-over-slow crossover inside a confirming regime is the entry trigger,
  * a protective stop sits a volatility multiple away and a take-profit target
    sits at a reward-to-risk multiple of that same distance,
  * exits fire when the stop is touched, the target is reached, or the trend
    inverts, whichever comes first.

Position sizing mirrors the live follow-trade model: notional is
``margin_budget * leverage`` and quantity is that notional divided by price,
rounded down to the instrument size precision. Only one position is held at a
time; there is no pyramiding and no same-bar stop-and-reverse.
"""
from decimal import Decimal, ROUND_DOWN
from typing import Optional

from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.data import Bar, BarType
from nautilus_trader.model.enums import OrderSide, TimeInForce
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.model.objects import Quantity
from nautilus_trader.trading.strategy import Strategy


class AetherTrendStrategyConfig(StrategyConfig):
    # Wiring fields injected by the managed backtest runner from backtest.yaml.
    instrument_id: Optional[InstrumentId] = None
    bar_type: Optional[BarType] = None
    instrument_ids: tuple[InstrumentId, ...] = ()
    bar_types: tuple[BarType, ...] = ()
    # Strategy tunables.
    fast_period: int = 12
    slow_period: int = 26
    trend_period: int = 50
    atr_period: int = 14
    atr_stop_mult: float = 2.0
    reward_risk: float = 1.5
    leverage: int = 3
    margin_budget: str = "1000"


def _ema_next(prev: Optional[float], value: float, period: int) -> float:
    if prev is None:
        return value
    alpha = 2.0 / (period + 1)
    return alpha * value + (1.0 - alpha) * prev


class AetherTrendStrategy(Strategy):
    def __init__(self, config: AetherTrendStrategyConfig) -> None:
        super().__init__(config)
        self.cfg = config
        self._n: int = 0
        self._fast: Optional[float] = None
        self._slow: Optional[float] = None
        self._trend: Optional[float] = None
        self._atr: Optional[float] = None
        self._prev_close: Optional[float] = None
        self._prev_diff: Optional[float] = None
        self._pos: str = "NONE"
        self._entry_px: float = 0.0
        self._stop_px: float = 0.0
        self._target_px: float = 0.0
        self._instrument: Optional[Instrument] = None

    def on_start(self) -> None:
        bar_type = self.cfg.bar_type or (
            self.cfg.bar_types[0] if self.cfg.bar_types else None
        )
        instrument_id = self.cfg.instrument_id or (
            self.cfg.instrument_ids[0] if self.cfg.instrument_ids else None
        )
        if bar_type is None or instrument_id is None:
            raise RuntimeError("bar_type and instrument_id must be set")
        self._instrument = self.cache.instrument(instrument_id)
        self.subscribe_bars(bar_type)

    def on_bar(self, bar: Bar) -> None:
        high = float(bar.high)
        low = float(bar.low)
        close = float(bar.close)

        # True range then ATR as an EMA of true range.
        if self._prev_close is None:
            true_range = high - low
        else:
            true_range = max(
                high - low,
                abs(high - self._prev_close),
                abs(low - self._prev_close),
            )
        self._atr = _ema_next(self._atr, true_range, self.cfg.atr_period)

        self._fast = _ema_next(self._fast, close, self.cfg.fast_period)
        self._slow = _ema_next(self._slow, close, self.cfg.slow_period)
        self._trend = _ema_next(self._trend, close, self.cfg.trend_period)
        self._prev_close = close
        self._n += 1

        warmup = max(self.cfg.trend_period, self.cfg.slow_period, self.cfg.atr_period) + 1
        if self._n < warmup or self._instrument is None:
            return

        diff = self._fast - self._slow  # type: ignore[operator]
        if self._prev_diff is None:
            self._prev_diff = diff
            return

        cross_up = self._prev_diff <= 0.0 < diff
        cross_down = self._prev_diff >= 0.0 > diff
        regime = self._regime()

        just_exited = False
        if self._pos == "LONG":
            if low <= self._stop_px or high >= self._target_px or cross_down:
                self._flatten(OrderSide.SELL)
                just_exited = True
        elif self._pos == "SHORT":
            if high >= self._stop_px or low <= self._target_px or cross_up:
                self._flatten(OrderSide.BUY)
                just_exited = True

        if self._pos == "NONE" and not just_exited:
            if cross_up and regime == "up":
                self._enter(OrderSide.BUY, close)
            elif cross_down and regime == "down":
                self._enter(OrderSide.SELL, close)

        self._prev_diff = diff

    def _regime(self) -> str:
        fast, slow, trend = self._fast, self._slow, self._trend
        if fast is None or slow is None or trend is None:
            return "flat"
        if fast > slow > trend:
            return "up"
        if fast < slow < trend:
            return "down"
        return "flat"

    def _enter(self, side: OrderSide, price: float) -> None:
        atr = self._atr
        if atr is None or atr <= 0.0:
            return
        risk = self.cfg.atr_stop_mult * atr
        if risk <= 0.0:
            return
        if side == OrderSide.BUY:
            stop = price - risk
            target = price + self.cfg.reward_risk * risk
        else:
            stop = price + risk
            target = price - self.cfg.reward_risk * risk
        qty = self._compute_qty(price)
        if qty is None:
            return
        self._submit(side, qty)
        self._pos = "LONG" if side == OrderSide.BUY else "SHORT"
        self._entry_px = price
        self._stop_px = stop
        self._target_px = target

    def _compute_qty(self, price: float) -> Optional[Quantity]:
        instrument = self._instrument
        if instrument is None or price <= 0.0:
            return None
        notional = Decimal(str(self.cfg.margin_budget)) * Decimal(int(self.cfg.leverage))
        raw = notional / Decimal(str(price))
        prec = instrument.size_precision
        step = Decimal(1).scaleb(-prec)
        rounded = raw.quantize(step, rounding=ROUND_DOWN)
        if rounded <= 0:
            return None
        return Quantity(rounded, prec)

    def _submit(self, side: OrderSide, quantity: Quantity) -> None:
        instrument = self._instrument
        if instrument is None:
            return
        order = self.order_factory.market(
            instrument_id=instrument.id,
            order_side=side,
            quantity=quantity,
            time_in_force=TimeInForce.GTC,
        )
        self.submit_order(order)

    def _flatten(self, side: OrderSide) -> None:
        instrument = self._instrument
        if instrument is None:
            self._pos = "NONE"
            return
        for position in self.cache.positions_open(instrument_id=instrument.id):
            self._submit(side, position.quantity)
        self._pos = "NONE"
        self._entry_px = 0.0
        self._stop_px = 0.0
        self._target_px = 0.0

    def on_stop(self) -> None:
        if self._instrument is not None:
            self.cancel_all_orders(self._instrument.id)
            self.close_all_positions(self._instrument.id)
