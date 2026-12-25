# pump24-crowdtape

Deterministic paper-trading bot for the make.fun
[Pump.fun 6H Paper Sprint (Dec 24 Alpha)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b)
(`pumpfun-replay/v2`, 10 SOL paper capital, ranked by net PnL on a fresh
6-hour final window; paper money only, no real funds).

## Strategy (details in STRATEGY.md, research in RESEARCH.md)

- **Lane A — clean crowd, young coin:** >= 12 distinct non-creator buyers,
  sell volume <= 3% of buy volume, creator never sold, reserve 8-45 SOL,
  price < 4x birth, >= 1 SOL net inflow in 5 minutes.
- **Lane B — confirmed momentum, mature coin:** +8%..+80% vs 30-minute
  base, near the 10-minute high, >= 2 SOL net inflow in 10 minutes from
  >= 6 buyers, creator never sold.
- **Probe lane — guardrail pacing:** 0.012 SOL clean-tape round trips
  front-load the >= 20-coin guardrail on a 4 + 5/hour schedule (cap 28),
  using at most 3 of 5 position slots.
- **Size:** `min(0.5 SOL, 1%-of-reserve order cap)`, 0.05 SOL floor,
  2.5 SOL max exposure, one main entry per coin.
- **Exits:** TP +15%, 5% trailing stop armed at +8%, SL -8%, fade and
  time stops, same-batch rug exit on creator sell or a > 8%-of-reserve
  dump. New main entries halt at 25% equity drawdown.
- **Deterministic:** no clock, no randomness, no environment reads; two
  executions produce byte-identical action logs.

## Local validation (dev kit, `grade-local --driver process`)

- **Net PnL +0.561137 SOL**, 102 fills, 51 round trips / 51 coins,
  win rate 54.9%, max drawdown 0.50%, guardrails met.
- **At 2x fees: +0.368612 SOL.** 90% interval +0.243 .. +0.884 SOL;
  without the 3 best coins +0.36 SOL.
- Stress (`grade-local --stress 8`): median -0.06 SOL, p10 -0.25,
  p90 +0.19; 4 of 8 rebuilt copies lost money and the dev score sits
  above all 8 (both kit warnings fire). Rebuilt copies break tape
  continuity, so this is a spread warning — the dev score leans on this
  window's coins — not a forecast of the continuous final window.

## Layout

- `main.py` — the bot (Python 3.13, standard library only).
- `vendor/makefun_bot.py` — the kit SDK, vendored byte-for-byte.
- `RESEARCH.md` — mechanism/signal/risk/preparation/decision note.
- `STRATEGY.md` — parameters, iteration trail, honest limits.
- `LICENSE` — MIT (SPDX-License-Identifier: MIT).
