# AetherAI · NVDA Trend-Momentum

A disciplined, fully deterministic trend-and-momentum strategy on the **NVDAUSDT**
US-stock perpetual. Every decision is reconstructable from public price bars — no
black box, no fabricated data. Built for the Bitget AI Base Camp Hackathon S2
(Agentic Trading track) as an official Playbook with `backtest_support: full`.

---

## English

### Overview
AetherAI trades a single US-stock perpetual (NVDA) with a rules-based signal that
aims to capture the sustained middle of a directional move and stand aside when
the tape is indecisive. It runs in two modes the platform selects for it:

- **Historical** — assembles a deep, *real* NVDAUSDT 1-hour history from the
  managed Bitget kline feed (paginated backward past the 1000-row cap), replays it
  through a Nautilus backtest, and reports audited metrics plus an equity chart.
- **Live / paper** — recomputes the *same* indicators on the newest closed bars,
  explains the decision in plain language, and (when following) reconciles the
  contract position.

### Strategy logic (策略)
Three exponential moving averages define the picture: a fast average, a slower
average, and a slow context average. Their stacking defines a **regime**
(up when fast > slow > context, down when fast < slow < context, otherwise flat).
A 14-period ATR measures volatility for position risk.

### Entry — opening a position (开仓)
- **Long** when the fast average crosses **above** the slow average *inside a
  confirmed up-regime*.
- **Short** on the mirror condition inside a confirmed down-regime.
- No fading extremes, no pyramiding, no anticipating a cross before it prints.
  One position at a time.

### Exit — closing a position (平仓)
On each entry the strategy fixes a protective frame:
- a **stop** at `2.0 × ATR` from entry,
- a **take-profit target** at `1.5 ×` that stop distance (reward-to-risk 1.5).

A position closes when the stop is touched, the target is reached, or the trend
inverts (opposite crossover) — whichever comes first.

### Risk management (风险)
- **Leverage** is capped at **5×** (default 3×); it scales exposure, not selectivity.
- **Margin budget** (default 1000 USDT) is the per-strategy capital cap and the
  denominator for reported strategy return.
- Sizing = `margin_budget × leverage ÷ price`, rounded down to instrument precision.
- A **stale-feed guard** refuses to act when the newest closed bar is older than a
  configurable window (default 48h) — wide enough to bridge overnight/weekend
  equity-session gaps and feed-ingestion lag, tight enough to veto a frozen feed.

### Tunable parameters
| Parameter | Default | Range | Meaning |
|---|---|---|---|
| `trading_symbols` | `NVDAUSDT` | NVDAUSDT / AAPLUSDT / TSLAUSDT | US-stock perpetual to trade |
| `leverage` | `3` | 1–5 | Exposure multiplier (capped at 5×) |
| `margin_budget` | `1000` | any positive | Per-strategy capital cap (USDT) |
| `max_stale_hours` | `48` | any positive | Freshness window for the live guard |

### Explainability
Every emitted signal carries structured `metrics` (regime, the three EMAs, ATR,
crossover state, implied stop/target, data freshness) and a human-readable
`rationale` in `meta`, so a judge or subscriber can audit *why* the agent acted or
held on any given bar.

### Data & honesty
- Historical replay uses **real** NVDAUSDT hourly candles from the managed feed
  (`exchange="bitget"`). If the feed returns nothing, the run emits an honest
  `watch` with `rows: 0` — it never fabricates candles, fills, or metrics.
- `total_trades == 0` is reported as an honest no-trade outcome; thresholds are
  never loosened to manufacture activity.

### Risks & disclaimers
Trend-following underperforms in choppy, range-bound tape where the averages flip
repeatedly, producing whipsaw losses. Gaps around catalysts and thin liquidity
widen slippage and deepen drawdown. Live execution pays fees and slippage that
erode edge. **Past backtest performance is not a guarantee of live results.**

---

## 中文

### 概述
AetherAI 是一套完全确定性的趋势动量**策略**，交易单一美股永续合约 **NVDAUSDT**。
每一个决策都可以由公开的价格 K 线完整复现，没有黑箱，也绝不伪造数据。平台会为它选择
两种运行模式：**历史回测**（用真实的 NVDAUSDT 一小时 K 线做 Nautilus 回放并输出审计指标）
与**实盘 / 模拟盘**（在最新已收盘 K 线上重算相同指标、给出可解释的决策，并在跟单时对齐持仓）。

### 策略原理
三条指数移动平均线（快线、慢线、慢速背景线）共同定义**市场状态（regime）**：
快线 > 慢线 > 背景线为上行，快线 < 慢线 < 背景线为下行，其余为震荡。ATR 用于衡量波动率。

### 开仓
- 当快线在**确认的上行状态**内**上穿**慢线时**开仓**做多；
- 当快线在**确认的下行状态**内下穿慢线时开仓做空。
- 不抄底摸顶、不加仓、不提前预判交叉，同一时间只持有一个仓位。

### 平仓
每次开仓即设定风险框架：止损位于入场价 `2.0 × ATR` 处，止盈目标为该止损距离的 `1.5` 倍
（盈亏比 1.5）。当触及止损、达到止盈、或趋势反转（反向交叉）时**平仓**，以先到者为准。

### 风险
- **杠杆**上限为 **5 倍**（默认 3 倍），只放大敞口、不改变选择性；
- **保证金预算**（默认 1000 USDT）为单策略资金上限，也是收益率的计算分母；
- **数据陈旧保护**：当最新已收盘 K 线超过可配置的时间窗口（默认 48 小时）时拒绝交易，
  既能容忍美股隔夜 / 周末的休市缺口与数据延迟，又能否决真正冻结的行情源。

### 风险提示
趋势策略在震荡区间会因均线反复交叉而产生连续的假突破亏损；重大事件的跳空与流动性不足会
放大滑点与回撤；实盘还需支付手续费与滑点。**历史回测表现不代表未来实盘结果。**

---

*AetherAI — Research → Regime → Momentum → Risk-checked execution. Nothing fabricated.*
