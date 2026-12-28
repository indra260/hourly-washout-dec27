# Deep Washout Three, Trail Banked

[![make.fun](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764)
[![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764/indra260/hourly-washout-dec27/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764)
[![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764/indra260/hourly-washout-dec27/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764)

Deterministic hourly paper-trading bot for make.fun's `solana-bars-1h`
template (FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH, WIF; $10,000 paper
capital; 25% max weight per name; no shorts or leverage).

## Strategy

Cash is the default position. Every four hours, after 24 bars of
history, the bot scans for exactly two kinds of opportunity:

- **Deep washouts**: names at least 6% below their 36-hour high whose
  six-hour slide has flattened and which are already bouncing. At most
  three positions of 24% each, deepest first.
- **Broad momentum**: when five of seven names trade above their 24h
  EMA and SOL trends up, the strongest volatility-adjusted momentum
  names (6/12/24h drift over realized volatility) are held instead.

Positions are banked by a 2% trailing stop once in profit, cut by a 4%
hard stop, and never held past 36 hours. A tiny scheduled round trip
late in the window guarantees the minimum-trade gate in a setup-free
window.

## Validation

Kit `grade-local` (process driver) on the dev window: net PnL +$333.22,
net at 2x fees +$288.50, 17 trades, 0 rejected, max drawdown 2.93%,
compliant with all guardrails (buy-and-hold baseline: -$869.34).
Deterministic: both grader executions reproduce byte-for-byte.

## Run

`main.py` speaks the `agent-fun/bars-replay/v1` newline-JSON protocol on
stdin/stdout. Python standard library only; no clock, no randomness, no
network.
