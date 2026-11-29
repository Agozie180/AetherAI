"""Entry point for the AetherAI NVDA Trend-Momentum Playbook.

For ``backtest_support: full`` Playbooks the platform injects the evaluation
mode; this module routes on it.

* Historical — assemble a deep, real NVDAUSDT 1h perpetual history from the
  managed Bitget kline feed (the feed caps every request at 1000 rows, so the
  window is stitched by walking ``end_time`` backward), replay it through the
  deterministic Nautilus strategy in ``strategy.py``, and emit audited metrics
  plus a chart. Nothing is fabricated: if the feed returns no bars the run
  emits an honest ``watch`` with ``rows: 0``.
* Live — recompute the *same* deterministic indicators (three EMAs, ATR,
  regime, crossover) on the newest closed bars, explain the decision in
  human-readable terms, refuse to act on a frozen feed, and (when following)
  reconcile the contract position.
"""
import math
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from getagent import backtest, data, runtime

_INTERVAL = "1h"
_INTERVAL_MS = 60 * 60 * 1000
# The managed kline feed hard-caps each response at 1000 rows and truncation is
# anchored to the window end, so a single call returns only the most recent
# ~41 days of hourly bars. We stitch pages backward until the feed reaches the
# instrument's real launch (_HISTORY_FLOOR_MS), so the replay covers the
# COMPLETE real NVDAUSDT perpetual history — the same bars the platform's
# managed engine replays over the matching execution window in backtest.yaml,
# so signal_output and the persisted metrics card agree.
_PAGE_LIMIT = 1000
_MAX_PAGES = 12
# Real NVDAUSDT perpetual data on Bitget begins here. The instrument is a
# recently-listed US-stock perp whose Bitget launch is 2026-07-03; the daily
# series and the perp itself start at this instant. The managed aggregator pads
# the *hourly* series before this point with pre-listing backfill — zero-volume
# flat bars (verified: constant OHLC with volume 0) and stock-proxy-derived
# candles that never traded on the perp. We floor the assembled history here so
# the replay runs exclusively on genuine perp bars: nothing synthetic is ever
# fed to the strategy, and main.py's replay window matches the managed engine's.
_HISTORY_FLOOR_MS = 1783036800000  # 2026-07-03T00:00:00Z
# US-stock perpetual feeds can carry thin overnight hours, and the managed
# aggregator ingests stock-perp candles with a material lag. The stale guard is
# therefore deliberately wide: it exists to veto a genuinely frozen feed, not to
# reject a normal low-liquidity hour. Subscribers can tune it.
_DEFAULT_MAX_STALE_HOURS = 48


# --------------------------------------------------------------------------- #
# Small shared helpers (mirrors the shape of the reference Playbooks).
# --------------------------------------------------------------------------- #
def _decimal(value: object, default: str = "0") -> Decimal:
    try:
        return Decimal(str(value if value not in (None, "") else default))
    except (InvalidOperation, ValueError):
        return Decimal(default)


def _records(response: object) -> list[dict[str, object]]:
    return [dict(row) for row in data.to_records(response)]


def _sanitize(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _sanitize_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    return {key: _sanitize(val) for key, val in metrics.items()}


def _ema_next(prev: Optional[float], value: float, period: int) -> float:
    # Same recurrence the Nautilus strategy uses, so the live read of the market
    # is identical to what the backtest would have computed on the same bars.
    if prev is None:
        return value
    alpha = 2.0 / (period + 1)
    return alpha * value + (1.0 - alpha) * prev


def _float(value: object) -> Optional[float]:
    try:
        out = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _bar_open_ms(row: dict[str, object]) -> Optional[int]:
    value = row.get("time")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


# --------------------------------------------------------------------------- #
# Historical: assemble deep real history, then replay.
# --------------------------------------------------------------------------- #
def _fetch_kline_page(symbol: str, end_time_ms: Optional[int]) -> list[dict[str, object]]:
    # closed_only=True (the default, spelled out) keeps the currently-forming
    # candle out of the series; a half-formed tail bar would make the same
    # backtest return different numbers on every run.
    kwargs: dict[str, object] = {
        "symbol": symbol,
        "interval": _INTERVAL,
        "exchange": "bitget",
        "limit": _PAGE_LIMIT,
        "closed_only": True,
    }
    if end_time_ms is not None:
        kwargs["end_time"] = end_time_ms
    return _records(data.crypto.futures.kline(**kwargs))


def _assemble_history(symbol: str) -> list[dict[str, object]]:
    """Walk ``end_time`` backward, de-duplicating by open time, until the feed
    reaches the real-launch floor (``_HISTORY_FLOOR_MS``) or stops yielding
    older data. Bars before the floor are pre-listing backfill and are dropped,
    so the replay runs only on genuine perp candles. ``end_time`` is a loose
    upper bound on this feed, so overlaps are expected and removed by the
    ``seen`` map."""
    seen: dict[int, dict[str, object]] = {}
    anchor: Optional[int] = None

    for _ in range(_MAX_PAGES):
        try:
            rows = _fetch_kline_page(symbol, anchor)
        except Exception:
            # A paginated fetch failed (e.g. the feed rejected an out-of-range
            # end_time). Keep whatever real bars were already assembled rather
            # than aborting the one-shot run; the replay uses what we have.
            break
        if not rows:
            break
        stamps = [s for s in (_bar_open_ms(row) for row in rows) if s is not None]
        if not stamps:
            break
        raw_min = min(stamps)
        added = 0
        for row in rows:
            stamp = _bar_open_ms(row)
            if stamp is None or stamp < _HISTORY_FLOOR_MS:
                continue  # drop pre-listing backfill (zero-volume / stock-proxy)
            if stamp not in seen:
                seen[stamp] = row
                added += 1
        # This page already reaches the real launch — the complete real history
        # is covered, so stop (any older page is entirely backfill).
        if raw_min <= _HISTORY_FLOOR_MS:
            break
        next_anchor = raw_min - _INTERVAL_MS
        # No new bars, or the feed ignored end_time (no backward progress).
        if added == 0 or (anchor is not None and next_anchor >= anchor):
            break
        anchor = next_anchor

    return [seen[stamp] for stamp in sorted(seen)]


def _run_historical() -> None:
    cfg = runtime.manifest.get("strategy_config", {}) or {}
    symbol = str((cfg.get("trading_symbols") or ["NVDAUSDT"])[0])

    rows = _assemble_history(symbol)
    if not rows:
        runtime.emit_signal(
            action="watch",
            symbol=symbol,
            confidence=0.0,
            metrics={"rows": 0},
            meta={"reason": "no historical bars returned"},
        )
        return

    replay_frame = backtest.prepare_frame(rows, datetime_index="date")
    if replay_frame.empty:
        runtime.emit_signal(
            action="watch",
            symbol=symbol,
            confidence=0.0,
            metrics={"rows": 0},
            meta={"reason": "prepared replay frame is empty"},
        )
        return

    # Key must match backtest.yaml -> instrument.id.
    result = backtest.run(
        ohlcv_data={f"{symbol}.BITGET": replay_frame},
        spec=runtime.backtest_spec,
    )

    chart_path = backtest.generate_chart(result)
    summary = result.summary or {}
    net_pnl = _float(summary.get("net_pnl", 0)) or 0.0

    # The platform rewrites the persisted `total_return_pct` to the per-strategy
    # basis (net_pnl / manifest.strategy_config.margin_budget) from the emitted
    # `net_pnl`, exactly as the reference Playbooks rely on. So we emit the
    # engine's account-basis figure under `total_return_pct` and let the
    # platform convert, while also publishing our own strategy-basis computation
    # (`strategy_return_pct`) and the untouched account figure
    # (`account_return_pct`) for a self-checking audit trail.
    margin_budget = float(_decimal(cfg.get("margin_budget"), default="0"))
    strategy_return_pct = (net_pnl / margin_budget * 100.0) if margin_budget > 0 else None

    first_ts = int(replay_frame.index.min().timestamp() * 1000)
    last_ts = int(replay_frame.index.max().timestamp() * 1000)
    total_trades = int(getattr(result, "total_trades", 0) or 0)

    metrics = _sanitize_metrics(
        {
            "total_return_pct": result.total_return_pct,
            "account_return_pct": result.total_return_pct,
            "strategy_return_pct": strategy_return_pct,
            "net_pnl": net_pnl,
            "starting_balance": summary.get("starting_balance"),
            "sharpe_ratio": result.sharpe_ratio,
            "max_drawdown_pct": result.max_drawdown_pct,
            "win_rate": result.win_rate,
            "profit_factor": result.profit_factor,
            "total_trades": total_trades,
            "fill_count": getattr(result, "fill_count", None),
            "position_count": getattr(result, "position_count", None),
            "rows": len(replay_frame),
            "first_bar_ts": first_ts,
            "last_bar_ts": last_ts,
        }
    )

    runtime.emit_signal(
        action="long" if net_pnl > 0 else "watch",
        symbol=symbol,
        confidence=_sanitize(result.win_rate) or 0.0,
        metrics=metrics,
        meta={
            "chart_path": chart_path,
            "history_span_days": round((last_ts - first_ts) / (24 * _INTERVAL_MS), 1),
            "fast_period": cfg.get("fast_period"),
            "slow_period": cfg.get("slow_period"),
            "trend_period": cfg.get("trend_period"),
            "atr_period": cfg.get("atr_period"),
            "atr_stop_mult": cfg.get("atr_stop_mult"),
            "reward_risk": cfg.get("reward_risk"),
        },
    )


# --------------------------------------------------------------------------- #
# Live: recompute the deterministic read, explain it, then optionally follow.
# --------------------------------------------------------------------------- #
def _is_stale(last_bar_open_ms: Optional[int], max_stale_hours: float) -> bool:
    if last_bar_open_ms is None:
        return True
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    last_close_ms = last_bar_open_ms + _INTERVAL_MS
    return (now_ms - last_close_ms) > int(max_stale_hours * 60 * 60 * 1000)


def _regime(fast: float, slow: float, trend: float) -> str:
    if fast > slow > trend:
        return "up"
    if fast < slow < trend:
        return "down"
    return "flat"


def _compute_state(
    rows: list[dict[str, object]],
    fast_period: int,
    slow_period: int,
    trend_period: int,
    atr_period: int,
) -> Optional[dict[str, Any]]:
    fast = slow = trend = atr = None
    prev_close: Optional[float] = None
    prev_diff: Optional[float] = None
    diff: Optional[float] = None
    last_close: Optional[float] = None
    cross_up = cross_down = False
    count = 0

    for row in rows:
        high = _float(row.get("high"))
        low = _float(row.get("low"))
        close = _float(row.get("close"))
        if high is None or low is None or close is None:
            continue
        if prev_close is None:
            true_range = high - low
        else:
            true_range = max(high - low, abs(high - prev_close), abs(low - prev_close))
        atr = _ema_next(atr, true_range, atr_period)
        fast = _ema_next(fast, close, fast_period)
        slow = _ema_next(slow, close, slow_period)
        trend = _ema_next(trend, close, trend_period)
        prev_close = close
        last_close = close
        count += 1

        new_diff = fast - slow
        if diff is not None:
            prev_diff = diff
            cross_up = prev_diff <= 0.0 < new_diff
            cross_down = prev_diff >= 0.0 > new_diff
        diff = new_diff

    warmup = max(trend_period, slow_period, atr_period) + 2
    if count < warmup or fast is None or slow is None or trend is None or last_close is None:
        return {"ready": False, "rows": count, "warmup": warmup}

    return {
        "ready": True,
        "rows": count,
        "fast_ema": fast,
        "slow_ema": slow,
        "trend_ema": trend,
        "atr": atr,
        "regime": _regime(fast, slow, trend),
        "diff": diff,
        "prev_diff": prev_diff,
        "cross_up": cross_up,
        "cross_down": cross_down,
        "last_close": last_close,
    }


def _execute_contract_signal(
    *,
    symbol: str,
    action: str,
    margin_budget: str,
    leverage: int,
) -> dict[str, Any]:
    from getagent import trade

    if action not in ("long", "short"):
        return {"status": "no_action", "action": action}

    current = trade.contract.current_position(symbol=symbol)
    position = trade.helpers.find_contract_position(current, symbol=symbol)
    if position is not None and position.hold_side == action:
        return {"status": "already_positioned", "hold_side": position.hold_side}
    if position is not None:
        closed = trade.contract.close_position(symbol=symbol, hold_side=position.hold_side)
        if not trade.is_success(closed):
            raise RuntimeError(f"contract close failed: {closed}")

    qty_plan = trade.helpers.compute_qty(
        symbol=symbol,
        market="contract",
        budget_amount=margin_budget,
        leverage=leverage,
    )
    open_position = (
        trade.contract.open_long_market
        if action == "long"
        else trade.contract.open_short_market
    )
    result = open_position(symbol=symbol, qty=qty_plan.qty, leverage=leverage)
    if not trade.is_success(result):
        raise RuntimeError(f"contract open failed: {result}")
    return {"qty": str(qty_plan.qty), "result": result}


def _run_live() -> None:
    cfg = runtime.manifest.get("strategy_config", {}) or {}
    symbol = str((cfg.get("trading_symbols") or ["NVDAUSDT"])[0])
    fast_period = int(cfg.get("fast_period", 12) or 12)
    slow_period = int(cfg.get("slow_period", 26) or 26)
    trend_period = int(cfg.get("trend_period", 50) or 50)
    atr_period = int(cfg.get("atr_period", 14) or 14)
    atr_stop_mult = float(_decimal(cfg.get("atr_stop_mult"), default="2.0"))
    reward_risk = float(_decimal(cfg.get("reward_risk"), default="1.5"))
    leverage = int(cfg.get("leverage", 3) or 3)
    margin_budget = str(cfg.get("margin_budget", "1000") or "1000")
    max_stale_hours = float(_decimal(cfg.get("max_stale_hours"), default=str(_DEFAULT_MAX_STALE_HOURS)))

    lookback = max(trend_period * 4, 200)
    rows = _records(
        data.crypto.futures.kline(
            symbol=symbol,
            interval=_INTERVAL,
            exchange="bitget",
            limit=min(lookback, _PAGE_LIMIT),
            closed_only=True,
        )
    )
    rows = [row for row in rows if _bar_open_ms(row) is not None]
    rows.sort(key=lambda r: _bar_open_ms(r) or 0)

    state = _compute_state(rows, fast_period, slow_period, trend_period, atr_period)
    last_bar_ts = _bar_open_ms(rows[-1]) if rows else None
    stale = _is_stale(last_bar_ts, max_stale_hours)

    if state is None or not state.get("ready"):
        runtime.emit_signal(
            action="hold",
            symbol=symbol,
            confidence=0.0,
            metrics={"rows": (state or {}).get("rows", len(rows)), "data_stale": stale},
            meta={"reason": "insufficient closed bars for warmup"},
        )
        return

    regime = str(state["regime"])
    cross_up = bool(state["cross_up"])
    cross_down = bool(state["cross_down"])
    last_close = float(state["last_close"])
    atr = float(state["atr"]) if state["atr"] is not None else 0.0

    if cross_up and regime == "up":
        action = "long"
    elif cross_down and regime == "down":
        action = "short"
    else:
        action = "hold"
    if stale:
        action = "hold"

    # Implied protective frame for the signal, purely for explainability.
    stop = target = None
    if action == "long" and atr > 0:
        stop = last_close - atr_stop_mult * atr
        target = last_close + reward_risk * atr_stop_mult * atr
    elif action == "short" and atr > 0:
        stop = last_close + atr_stop_mult * atr
        target = last_close - reward_risk * atr_stop_mult * atr

    if stale:
        age_h = None
        if last_bar_ts is not None:
            age_h = round((int(datetime.now(timezone.utc).timestamp() * 1000) - (last_bar_ts + _INTERVAL_MS)) / 3_600_000, 1)
        rationale = (
            f"Newest closed bar is {age_h}h old (tolerance {max_stale_hours}h); "
            "refusing to act on a possibly frozen feed."
        )
    elif action == "long":
        rationale = (
            "Fast EMA crossed above slow EMA inside a confirmed up-regime "
            "(fast > slow > trend); entering long with an ATR-multiple stop and "
            "a reward-to-risk target."
        )
    elif action == "short":
        rationale = (
            "Fast EMA crossed below slow EMA inside a confirmed down-regime "
            "(fast < slow < trend); entering short with an ATR-multiple stop and "
            "a reward-to-risk target."
        )
    else:
        bits = []
        if not (cross_up or cross_down):
            bits.append("no fresh crossover on the latest bar")
        if regime == "flat":
            bits.append("regime not aligned (fast/slow/trend not stacked)")
        elif (cross_up and regime != "up") or (cross_down and regime != "down"):
            bits.append("crossover not confirmed by the broader regime")
        rationale = "Holding: " + "; ".join(bits or ["conditions unchanged"]) + "."

    confidence = 0.0 if (stale or action == "hold") else 0.72

    metrics = _sanitize_metrics(
        {
            "rows": int(state["rows"]),
            "regime": regime,
            "fast_ema": float(state["fast_ema"]),
            "slow_ema": float(state["slow_ema"]),
            "trend_ema": float(state["trend_ema"]),
            "atr": atr,
            "diff": _float(state["diff"]),
            "prev_diff": _float(state["prev_diff"]),
            "last_close": last_close,
            "implied_stop": stop,
            "implied_target": target,
            "last_bar_ts": last_bar_ts,
            "data_stale": stale,
            "max_stale_hours": max_stale_hours,
        }
    )
    meta = {
        "rationale": rationale,
        "cross_up": cross_up,
        "cross_down": cross_down,
        "fast_period": fast_period,
        "slow_period": slow_period,
        "trend_period": trend_period,
        "atr_period": atr_period,
        "atr_stop_mult": atr_stop_mult,
        "reward_risk": reward_risk,
        "leverage": leverage,
    }
    if stale:
        meta["reason"] = "stale market data: newest closed bar exceeds freshness window"

    runtime.emit_signal_or_follow(
        action=action,
        symbol=symbol,
        confidence=confidence,
        metrics=metrics,
        meta=meta,
        execute_trade=lambda: _execute_contract_signal(
            symbol=symbol,
            action=action,
            margin_budget=margin_budget,
            leverage=leverage,
        ),
    )


def run() -> None:
    if runtime.is_historical():
        _run_historical()
        return
    if runtime.is_live():
        _run_live()
        return
    raise ValueError(f"unsupported evaluation_mode={runtime.evaluation_mode!r}")


if __name__ == "__main__":
    run()
