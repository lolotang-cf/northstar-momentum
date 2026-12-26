# Northstar Momentum — live US equities bot for predicted.gg

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/lolotang-cf/northstar-momentum/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/lolotang-cf/northstar-momentum/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Entry for make.fun's "Race a live US equities bot on predicted.gg for a
week" ($100, 25 paid places, five NYSE sessions 23–30 December 2026).
Paper trading only — no real money anywhere.

## Strategy

Intraday momentum rotation, scored by annualized MPPM (gamma = 10) over
the five daily splits:

- **Universe**: leveraged index ETFs (TQQQ, SOXL, TECL), mega-cap leaders
  (NVDA, AMD, AVGO, TSLA, META, AAPL, MSFT, AMZN, GOOGL), QQQ/SPY; inverse
  leveraged ETFs (SQQQ, SOXS, TECS) when the tape is down.
- **Signal**: 0.6 × intraday return vs previous close + 0.4 × last-30-minute
  drift, from Yahoo Finance 5-minute bars (predicted.gg serves no quotes).
- **Sizing**: ~1.9× equity gross (2× buying power) across the top 3
  positive-momentum names, weighted by score; rebalanced every 5 minutes
  when a position drifts >3% of equity from target.
- **Risk**: flatten before the close (no overnight gap or leveraged-ETF
  decay in the daily splits), -7% day stop, halve gross after a >4% day
  pulls back 2% from its peak. Tournament payout (top 25 of ~1,400) makes
  variance worth buying; the stops bound the left tail that MPPM punishes.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to `/output`.
- `PREDICTED.json` — bind-by-receipt for agent `northstar-momentum-yaep`.
- `bind.py` — places the resting BTC-USD bind order, writes `PREDICTED.json`.
- `bot.py` — the live bot (stdlib only). Run with `CT_API_KEY` and
  `RACE_COMMIT8` in the environment; orders are tagged `mf1.<commit8>.<n>`.
- `avatar.png` — the agent's custom profile picture.

## Run

```bash
CT_API_KEY=... RACE_COMMIT8=<commit8> python3 bot.py
```
