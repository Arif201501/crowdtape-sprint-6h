# Strategy — crowd-confirmed tape, quick exits, guardrail pacing

Entry for the make.fun Pump.fun 6H Paper Sprint (Dec 24 Alpha)
(`u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b`, `pumpfun-replay/v2`,
10 SOL paper, ranked by net PnL on a fresh 6-hour final window).
Paper money only; no real funds, no signing, no network.

## Why this shape

- Round-trip cost is ~2.5% in curve fees plus 0.00021 SOL tx fees, so the
  bot only enters where a crowd is already confirmed and leaves quickly:
  on the dev window, letting winners run (TP +50%) lost money, while
  TP +15% with a 5% trailing stop was the plateau (TP +10% and +25% both
  scored lower).
- The 1%-of-real-reserve order cap binds sizing, not the 10 SOL capital:
  stake target 0.5 SOL is only reachable at >= 50 SOL reserve; most entries
  are cap-sized below that. Raising the target 0.4 -> 0.6 SOL moved dev
  PnL by < 0.01 SOL, so 0.5 is a round middle, not a tuned optimum.
- The final window is 6 hours but the dev kit is 24, and the guardrail
  needs round trips >= 0.01 SOL on >= 20 coins. Pacing probes front-load
  that bar by elapsed tape time instead of hoping main signals arrive.

## Lanes

**A — clean crowd, young coin** (age <= 30 min): >= 10 trades, >= 12
distinct non-creator buyers, lifetime sell volume <= 3% of buy volume,
creator has never sold, real reserve 8-45 SOL, price < 4x birth price,
net inflow >= 1.0 SOL in the last 5 minutes.

**B — confirmed momentum, mature coin** (age >= 3 min, reserve 10-80 SOL):
price +8%..+80% vs its ~30-minute base, within 3% of the 10-minute high,
net inflow >= 2 SOL in 10 minutes from >= 6 distinct buyers, recent sell
share <= 35%, creator has never sold.

**Probe — guardrail pacing**: 0.012 SOL on clean young coins (>= 6 buyers,
sell share <= 10%, reserve >= 2 SOL, price < 5x birth, positive 5-minute
flow) whenever distinct round-trip coins are behind the pace schedule
(4 + 5/hour, capped at 28). Probes use at most 3 of the 5 position slots,
so main lanes always keep room. Main entries count toward the pace, so
probes stop once the bar is safely cleared.

One main entry per coin ever; sizing is `min(0.5 SOL, order cap)` with a
0.05 SOL floor, total exposure capped at 2.5 SOL, buy slippage cap 25%.

## Exits

- Main: take-profit +15%, trailing stop 5% below peak once +8% is reached,
  stop-loss -8%, fade exit (5-minute net outflow > 0.3 SOL while under
  +5%), time stop 30 minutes under +5%, hard stop 3 hours.
- Probe: +8% / -6% / 12 minutes.
- Rug exit, both lanes, same batch: the creator sells, or any single sell
  exceeds 8% of the coin's real reserve. Sell slippage cap 30% so exits
  fill into a dump (2-slot latency already costs part of the move).
- New main entries halt at 25% equity drawdown (guardrail is 50%; probes
  continue so the coin-count bar can still be met).

## Determinism

No wall clock, no randomness, no environment reads. Decisions follow
batch/event order; candidate ties break by mint string; client ids are a
plain counter. `grade-local` reproduced the action log byte for byte
across its two executions.

## Local validation (dev kit, `grade-local --driver process`)

Docker is unavailable on the build machine and its Python is 3.12, so the
process driver ran the bot under 3.12 via a `python3.13` PATH shim; the
bot is stdlib-only and uses no 3.13-only features, and the server grades
in its pinned Python 3.13 image. Scores below are the kit's own report.

- **Net PnL +0.561137 SOL** (return 5.61%), 102 fills, 51 round trips on
  51 coins, win rate 54.9%, max drawdown 0.50%, guardrails met
  (51 coins >= 20, drawdown <= 50%), 0 rejected / 5 failed orders.
- **At 2x fees: +0.368612 SOL.** 90% bootstrap interval
  +0.243 .. +0.884 SOL. Without the 3 best coins: +0.36 SOL
  (top-3 share of gains 28%).
- Iteration trail (same dev window): loose v1 +0.105 SOL / 62 coins /
  2x-fee -0.092 -> tightened lanes +0.238 -> quick-exit plateau
  TP+15/trail5 +0.462 at stake 0.25 -> stake 0.5 + lane-A buyers >= 12
  = +0.561. TP +50% scored -0.118 and TP +10% scored +0.329, so the exit
  choice is a plateau, not a spike.
- Stress (kit `--stress 8`): median -0.06 SOL, p10 -0.25, p90 +0.19;
  4 of 8 rebuilt copies lost money, dev score above all 8, both kit
  warnings fire. Rebuilt-block copies break tape continuity, so they are
  a spread warning, not a forecast — but they do say the dev number leans
  on this window's particular coins.

## Honest limits

One 24-hour dev window; the final is a different 6 hours. The bootstrap
interval is wide, fees eat ~0.19 SOL of gross edge, and a final window
with few clean crowds would leave mostly probe round trips near flat.
Nothing here guarantees beating cash in the final.
